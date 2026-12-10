import hashlib
import json
from fastapi import HTTPException

from app.core.config import settings
from app.core.database import get_db
from app.models.schemas import PaperChunkOut, PaperExtractionOut, PaperOut
from app.services.analysis.local_extractor import extract_locally
from app.services.cache import get_cached_json, make_cache_key, set_cached_json
from app.services.llm_client import extract_with_llm, is_llm_configured
from app.services.paper_ingestion import _build_paper_node_content, now_iso, row_to_paper


def _chunk_content_hash(chunks: list[dict]) -> str:
    joined = "|".join(f"{c['id']}:{c['page_num']}:{len(c['text'])}" for c in chunks)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


def _parse_cached_extraction(raw_json: str | None) -> PaperExtractionOut | None:
    if not raw_json or raw_json.strip() in ("", "{}"):
        return None
    try:
        data = json.loads(raw_json)
        if not data or "mode" not in data:
            return None
        return PaperExtractionOut(**data)
    except Exception:
        return None


async def analyze_paper(
    paper_id: str,
    mode: str = "auto",
    force: bool = False,
) -> PaperOut:
    """Run or return cached structured analysis for a paper, grounded in SQLite chunks."""
    with get_db() as conn:
        paper_row = conn.execute("SELECT * FROM papers WHERE id = ?", (paper_id,)).fetchone()
        if not paper_row:
            raise HTTPException(status_code=404, detail="Paper not found")

        chunk_rows = conn.execute(
            "SELECT id, section_name, page_num, chunk_index, text FROM chunks WHERE paper_id = ? ORDER BY chunk_index ASC",
            (paper_id,),
        ).fetchall()

        chunks_dicts = [
            {
                "id": c["id"],
                "section_name": c["section_name"],
                "page_num": c["page_num"],
                "chunk_index": c["chunk_index"],
                "text": c["text"],
            }
            for c in chunk_rows
        ]
        chunks_out = [PaperChunkOut(**c) for c in chunks_dicts[:120]]

        existing = _parse_cached_extraction(paper_row["extraction_json"])
        if not force and existing is not None and paper_row["status"] == "analyzed":
            mode_matches = (
                mode == "auto"
                or (mode == "local" and existing.mode == "local_heuristic")
                or (mode == "llm" and existing.mode == "llm")
            )
            if mode_matches:
                return row_to_paper(paper_row, chunks=chunks_out)

        analysis_depth = paper_row["analysis_depth"]

    if mode == "llm" and not is_llm_configured():
        raise HTTPException(
            status_code=400,
            detail=(
                "BYOK LLM analysis is disabled. Configure RESEARCHGRAPH_LLM_PROVIDER "
                "and RESEARCHGRAPH_LLM_API_KEY environment variables or use local mode."
            ),
        )

    use_llm = mode == "llm" or (mode == "auto" and is_llm_configured())
    chunk_sig = _chunk_content_hash(chunks_dicts)
    extraction: PaperExtractionOut | None = None

    if use_llm:
        cache_key = make_cache_key(
            "paper_analysis_llm",
            {
                "paper_id": paper_id,
                "depth": analysis_depth,
                "sig": chunk_sig,
                "provider": settings.llm_provider,
                "model": settings.llm_model,
            },
        )
        if not force:
            cached = get_cached_json(cache_key)
            if cached is not None:
                extraction = PaperExtractionOut(**cached)

        if extraction is None:
            try:
                extraction = await extract_with_llm(chunks_dicts, analysis_depth)
                set_cached_json(
                    cache_key,
                    "paper_analysis_llm",
                    extraction.model_dump(),
                    ttl_hours=settings.analysis_cache_ttl_hours,
                )
            except Exception as exc:
                if mode == "llm":
                    raise HTTPException(status_code=502, detail=f"LLM analysis failed: {exc}") from exc
                extraction = extract_locally(chunks_dicts, analysis_depth)
                extraction.warning = f"Optional LLM unavailable ({exc}); fell back to local heuristic extraction."
    else:
        extraction = extract_locally(chunks_dicts, analysis_depth)

    now = now_iso()
    with get_db() as conn:
        conn.execute(
            "UPDATE papers SET extraction_json = ?, status = 'analyzed' WHERE id = ?",
            (json.dumps(extraction.model_dump()), paper_id),
        )
        updated_row = conn.execute("SELECT * FROM papers WHERE id = ?", (paper_id,)).fetchone()

        existing_node = conn.execute(
            "SELECT content_json FROM canvas_nodes WHERE ref_id = ? AND node_type = 'paper'",
            (paper_id,),
        ).fetchone()
        existing_body = ""
        if existing_node:
            existing_body = json.loads(existing_node["content_json"] or "{}").get("body", "")

        node_content = json.dumps(
            _build_paper_node_content(updated_row, len(chunks_dicts), existing_body)
        )
        conn.execute(
            "UPDATE canvas_nodes SET content_json = ?, updated_at = ? WHERE ref_id = ? AND node_type = 'paper'",
            (node_content, now, paper_id),
        )

    return row_to_paper(updated_row, chunks=chunks_out)
