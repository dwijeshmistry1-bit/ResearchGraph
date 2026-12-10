from pathlib import Path
from fastapi import APIRouter, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse

from app.core.config import settings
from app.core.database import get_db
from app.models.schemas import PaperAnalyzeRequest, PaperChunkOut, PaperOut, PaperUploadResponse
from app.services.analysis.paper_analyzer import analyze_paper
from app.services.paper_ingestion import (
    ingest_pdf_paper,
    row_to_paper,
    try_download_oa_pdf,
    upgrade_paper_with_pdf,
)


router = APIRouter(tags=["papers"])


@router.post(
    "/workspaces/{workspace_id}/papers/upload",
    response_model=PaperUploadResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_pdf(
    workspace_id: str,
    file: UploadFile = File(...),
    pos_x: float = Form(240.0),
    pos_y: float = Form(180.0),
) -> PaperUploadResponse:
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported")

    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Uploaded PDF is empty")
    if len(raw_bytes) > settings.max_upload_bytes:
        raise HTTPException(status_code=413, detail="PDF exceeds 50 MB size limit")

    with get_db() as conn:
        ws = conn.execute("SELECT id FROM workspaces WHERE id = ?", (workspace_id,)).fetchone()
        if not ws:
            raise HTTPException(status_code=404, detail="Workspace not found")
        try:
            paper, node, deduplicated = ingest_pdf_paper(
                conn,
                workspace_id,
                raw_bytes,
                file.filename,
                pos_x=pos_x,
                pos_y=pos_y,
                source_type="uploaded",
            )
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"Failed to parse PDF: {exc}") from exc

    return PaperUploadResponse(paper=paper, node=node, deduplicated=deduplicated)


@router.get("/papers/{paper_id}", response_model=PaperOut)
def get_paper(paper_id: str) -> PaperOut:
    with get_db() as conn:
        row = conn.execute("SELECT * FROM papers WHERE id = ?", (paper_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Paper not found")
        chunk_rows = conn.execute(
            "SELECT id, section_name, page_num, chunk_index, text FROM chunks WHERE paper_id = ? ORDER BY chunk_index ASC LIMIT 120",
            (paper_id,),
        ).fetchall()
    chunks = [
        PaperChunkOut(
            id=c["id"],
            section_name=c["section_name"],
            page_num=c["page_num"],
            chunk_index=c["chunk_index"],
            text=c["text"],
        )
        for c in chunk_rows
    ]
    return row_to_paper(row, chunks=chunks)


@router.post("/papers/{paper_id}/analyze", response_model=PaperOut)
async def analyze_paper_endpoint(
    paper_id: str,
    payload: PaperAnalyzeRequest | None = None,
) -> PaperOut:
    req = payload or PaperAnalyzeRequest()
    return await analyze_paper(paper_id, mode=req.mode, force=req.force)


@router.post("/papers/{paper_id}/fetch-fulltext", response_model=PaperOut)
async def fetch_paper_fulltext(paper_id: str) -> PaperOut:
    with get_db() as conn:
        row = conn.execute("SELECT * FROM papers WHERE id = ?", (paper_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Paper not found")
        if row["analysis_depth"] == "full_text" and row["pdf_path"]:
            return get_paper(paper_id)
        oa_url = row["oa_url"]
        if not oa_url:
            raise HTTPException(status_code=400, detail="No open-access PDF URL available for this paper")

    raw_bytes, warning = await try_download_oa_pdf(oa_url)
    if raw_bytes is None:
        raise HTTPException(status_code=502, detail=warning or "Failed to fetch open-access PDF")

    with get_db() as conn:
        row = conn.execute("SELECT * FROM papers WHERE id = ?", (paper_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Paper not found")
        try:
            upgrade_paper_with_pdf(conn, row, raw_bytes, f"{paper_id}.pdf")
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"Failed to parse fetched PDF: {exc}") from exc

    return get_paper(paper_id)


@router.get("/papers/{paper_id}/pdf")
def download_paper_pdf(paper_id: str):
    with get_db() as conn:
        row = conn.execute("SELECT title, pdf_path FROM papers WHERE id = ?", (paper_id,)).fetchone()
        if not row or not row["pdf_path"]:
            raise HTTPException(status_code=404, detail="PDF file not available for this paper")
    pdf_path = Path(row["pdf_path"])
    if not pdf_path.exists():
        raise HTTPException(status_code=404, detail="PDF file missing on disk")
    return FileResponse(path=pdf_path, media_type="application/pdf", filename=f"{row['title'][:60]}.pdf")
