from datetime import datetime, timezone
import json
import sqlite3
import uuid
import httpx

from app.api.canvas import row_to_node
from app.core.config import settings
from app.core.database import ensure_storage_dirs
from app.models.schemas import CanvasNodeOut, PaperChunkOut, PaperExtractionOut, PaperOut
from app.services.pdf_parser import ParsedPDF, parse_pdf_bytes


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_extraction_json(raw_json: str | None) -> PaperExtractionOut | None:
    if not raw_json or raw_json.strip() in ("", "{}"):
        return None
    try:
        data = json.loads(raw_json)
        if not data or "mode" not in data:
            return None
        return PaperExtractionOut(**data)
    except Exception:
        return None


def row_to_paper(row: sqlite3.Row, chunks: list[PaperChunkOut] | None = None) -> PaperOut:
    return PaperOut(
        id=row["id"],
        workspace_id=row["workspace_id"],
        source_type=row["source_type"],
        analysis_depth=row["analysis_depth"],
        doi=row["doi"],
        arxiv_id=row["arxiv_id"],
        s2_id=row["s2_id"],
        openalex_id=row["openalex_id"],
        oa_url=row["oa_url"],
        file_hash=row["file_hash"],
        title=row["title"],
        authors=json.loads(row["authors_json"] or "[]"),
        year=row["year"],
        venue=row["venue"] or "",
        citation_count=row["citation_count"] or 0,
        page_count=row["page_count"] or 0,
        raw_abstract=row["raw_abstract"] or "",
        status=row["status"],
        created_at=row["created_at"],
        extraction=_parse_extraction_json(row["extraction_json"]),
        chunks=chunks or [],
    )


def _build_paper_node_content(
    paper_row: sqlite3.Row,
    chunk_count: int,
    existing_body: str = "",
) -> dict:
    extraction = _parse_extraction_json(paper_row["extraction_json"])
    payload = {
        "paper_id": paper_row["id"],
        "source_type": paper_row["source_type"],
        "analysis_depth": paper_row["analysis_depth"],
        "authors": json.loads(paper_row["authors_json"] or "[]"),
        "year": paper_row["year"],
        "venue": paper_row["venue"] or "",
        "citation_count": paper_row["citation_count"] or 0,
        "doi": paper_row["doi"],
        "arxiv_id": paper_row["arxiv_id"],
        "oa_url": paper_row["oa_url"],
        "page_count": paper_row["page_count"] or 0,
        "abstract": paper_row["raw_abstract"] or "",
        "chunk_count": chunk_count,
        "analyzed": extraction is not None,
        "analysis_mode": extraction.mode if extraction else None,
    }
    if existing_body:
        payload["body"] = existing_body
    return payload


def ensure_paper_canvas_node(
    conn: sqlite3.Connection,
    workspace_id: str,
    paper_row: sqlite3.Row,
    pos_x: float,
    pos_y: float,
    chunk_count: int,
) -> CanvasNodeOut:
    existing_node = conn.execute(
        "SELECT * FROM canvas_nodes WHERE workspace_id = ? AND ref_id = ? AND node_type = 'paper'",
        (workspace_id, paper_row["id"]),
    ).fetchone()
    if existing_node:
        return row_to_node(existing_node)

    now = now_iso()
    node_id = str(uuid.uuid4())
    content = _build_paper_node_content(paper_row, chunk_count)
    conn.execute(
        """
        INSERT INTO canvas_nodes (
            id, workspace_id, node_type, ref_id, title, content_json,
            pos_x, pos_y, pinned, created_at, updated_at
        ) VALUES (?, ?, 'paper', ?, ?, ?, ?, ?, 0, ?, ?)
        """,
        (
            node_id,
            workspace_id,
            paper_row["id"],
            paper_row["title"],
            json.dumps(content),
            pos_x,
            pos_y,
            now,
            now,
        ),
    )
    row = conn.execute("SELECT * FROM canvas_nodes WHERE id = ?", (node_id,)).fetchone()
    return row_to_node(row)


def _index_chunks(conn: sqlite3.Connection, paper_id: str, parsed: ParsedPDF) -> int:
    conn.execute("DELETE FROM chunks_fts WHERE paper_id = ?", (paper_id,))
    conn.execute("DELETE FROM chunks WHERE paper_id = ?", (paper_id,))
    for chunk in parsed.chunks:
        chunk_id = str(uuid.uuid4())
        conn.execute(
            """
            INSERT INTO chunks (id, paper_id, section_name, page_num, chunk_index, text)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (chunk_id, paper_id, chunk.section_name, chunk.page_num, chunk.chunk_index, chunk.text),
        )
        conn.execute(
            "INSERT INTO chunks_fts (chunk_id, paper_id, text) VALUES (?, ?, ?)",
            (chunk_id, paper_id, chunk.text),
        )
    return len(parsed.chunks)


def ingest_pdf_paper(
    conn: sqlite3.Connection,
    workspace_id: str,
    raw_bytes: bytes,
    filename: str,
    pos_x: float = 240.0,
    pos_y: float = 180.0,
    source_type: str = "uploaded",
    metadata_overrides: dict | None = None,
) -> tuple[PaperOut, CanvasNodeOut, bool]:
    """Parse PDF bytes, deduplicate by file hash, index chunks, and ensure canvas node."""
    parsed = parse_pdf_bytes(raw_bytes, filename)
    ensure_storage_dirs()
    now = now_iso()

    existing = conn.execute(
        "SELECT * FROM papers WHERE workspace_id = ? AND file_hash = ?",
        (workspace_id, parsed.file_hash),
    ).fetchone()
    if existing:
        chunk_count = conn.execute(
            "SELECT COUNT(*) FROM chunks WHERE paper_id = ?", (existing["id"],)
        ).fetchone()[0]
        node = ensure_paper_canvas_node(conn, workspace_id, existing, pos_x, pos_y, chunk_count)
        return row_to_paper(existing), node, True

    pdf_file_path = settings.pdf_dir / f"{parsed.file_hash}.pdf"
    if not pdf_file_path.exists():
        pdf_file_path.write_bytes(raw_bytes)

    meta = metadata_overrides or {}
    title = meta.get("title") or parsed.title
    authors = meta.get("authors") if meta.get("authors") else parsed.authors
    abstract = meta.get("raw_abstract") or parsed.raw_abstract

    paper_id = str(uuid.uuid4())
    conn.execute(
        """
        INSERT INTO papers (
            id, workspace_id, source_type, analysis_depth,
            doi, arxiv_id, s2_id, openalex_id, oa_url,
            file_hash, pdf_path, title, authors_json,
            year, venue, citation_count, page_count, raw_abstract, status, created_at
        ) VALUES (?, ?, ?, 'full_text', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'parsed', ?)
        """,
        (
            paper_id,
            workspace_id,
            source_type,
            meta.get("doi"),
            meta.get("arxiv_id"),
            meta.get("s2_id"),
            meta.get("openalex_id"),
            meta.get("oa_url"),
            parsed.file_hash,
            str(pdf_file_path),
            title,
            json.dumps(authors),
            meta.get("year"),
            meta.get("venue") or "",
            int(meta.get("citation_count") or 0),
            parsed.page_count,
            abstract,
            now,
        ),
    )

    chunk_count = _index_chunks(conn, paper_id, parsed)
    conn.execute("UPDATE workspaces SET updated_at = ? WHERE id = ?", (now, workspace_id))

    paper_row = conn.execute("SELECT * FROM papers WHERE id = ?", (paper_id,)).fetchone()
    node = ensure_paper_canvas_node(conn, workspace_id, paper_row, pos_x, pos_y, chunk_count)
    return row_to_paper(paper_row), node, False


def upgrade_paper_with_pdf(
    conn: sqlite3.Connection,
    paper_row: sqlite3.Row,
    raw_bytes: bytes,
    filename: str,
) -> PaperOut:
    """Attach parsed full-text PDF chunks to an existing abstract-only discovered paper."""
    parsed = parse_pdf_bytes(raw_bytes, filename)
    ensure_storage_dirs()
    pdf_file_path = settings.pdf_dir / f"{parsed.file_hash}.pdf"
    if not pdf_file_path.exists():
        pdf_file_path.write_bytes(raw_bytes)

    now = now_iso()
    abstract = paper_row["raw_abstract"] or parsed.raw_abstract
    conn.execute(
        """
        UPDATE papers
        SET analysis_depth = 'full_text',
            file_hash = ?,
            pdf_path = ?,
            page_count = ?,
            raw_abstract = ?,
            extraction_json = '{}',
            status = 'parsed'
        WHERE id = ?
        """,
        (parsed.file_hash, str(pdf_file_path), parsed.page_count, abstract, paper_row["id"]),
    )
    chunk_count = _index_chunks(conn, paper_row["id"], parsed)
    updated_row = conn.execute("SELECT * FROM papers WHERE id = ?", (paper_row["id"],)).fetchone()

    existing_node = conn.execute(
        "SELECT content_json FROM canvas_nodes WHERE ref_id = ? AND node_type = 'paper'",
        (paper_row["id"],),
    ).fetchone()
    existing_body = ""
    if existing_node:
        existing_body = json.loads(existing_node["content_json"] or "{}").get("body", "")
    node_content = json.dumps(_build_paper_node_content(updated_row, chunk_count, existing_body))
    conn.execute(
        "UPDATE canvas_nodes SET content_json = ?, updated_at = ? WHERE ref_id = ? AND node_type = 'paper'",
        (node_content, now, paper_row["id"]),
    )
    return row_to_paper(updated_row)


def find_existing_discovered_paper(
    conn: sqlite3.Connection,
    workspace_id: str,
    doi: str | None,
    arxiv_id: str | None,
    s2_id: str | None,
    openalex_id: str | None,
    title: str,
) -> sqlite3.Row | None:
    if doi:
        row = conn.execute(
            "SELECT * FROM papers WHERE workspace_id = ? AND lower(doi) = ?",
            (workspace_id, doi.lower()),
        ).fetchone()
        if row:
            return row
    if arxiv_id:
        row = conn.execute(
            "SELECT * FROM papers WHERE workspace_id = ? AND lower(arxiv_id) = ?",
            (workspace_id, arxiv_id.lower()),
        ).fetchone()
        if row:
            return row
    if s2_id:
        row = conn.execute(
            "SELECT * FROM papers WHERE workspace_id = ? AND s2_id = ?",
            (workspace_id, s2_id),
        ).fetchone()
        if row:
            return row
    if openalex_id:
        row = conn.execute(
            "SELECT * FROM papers WHERE workspace_id = ? AND openalex_id = ?",
            (workspace_id, openalex_id),
        ).fetchone()
        if row:
            return row
    return conn.execute(
        "SELECT * FROM papers WHERE workspace_id = ? AND lower(title) = ?",
        (workspace_id, title.strip().lower()),
    ).fetchone()


def ingest_abstract_only_paper(
    conn: sqlite3.Connection,
    workspace_id: str,
    candidate: dict,
    pos_x: float,
    pos_y: float,
) -> tuple[PaperOut, CanvasNodeOut, bool]:
    existing = find_existing_discovered_paper(
        conn,
        workspace_id,
        candidate.get("doi"),
        candidate.get("arxiv_id"),
        candidate.get("s2_id"),
        candidate.get("openalex_id"),
        candidate["title"],
    )
    if existing:
        chunk_count = conn.execute(
            "SELECT COUNT(*) FROM chunks WHERE paper_id = ?", (existing["id"],)
        ).fetchone()[0]
        node = ensure_paper_canvas_node(conn, workspace_id, existing, pos_x, pos_y, chunk_count)
        return row_to_paper(existing), node, True

    now = now_iso()
    paper_id = str(uuid.uuid4())
    raw_abstract = (candidate.get("raw_abstract") or "").strip()

    conn.execute(
        """
        INSERT INTO papers (
            id, workspace_id, source_type, analysis_depth,
            doi, arxiv_id, s2_id, openalex_id, oa_url,
            title, authors_json, year, venue, citation_count,
            page_count, raw_abstract, status, created_at
        ) VALUES (?, ?, 'discovered', 'abstract_only', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, 'parsed', ?)
        """,
        (
            paper_id,
            workspace_id,
            candidate.get("doi"),
            candidate.get("arxiv_id"),
            candidate.get("s2_id"),
            candidate.get("openalex_id"),
            candidate.get("oa_url"),
            candidate["title"],
            json.dumps(candidate.get("authors") or []),
            candidate.get("year"),
            candidate.get("venue") or "",
            int(candidate.get("citation_count") or 0),
            raw_abstract,
            now,
        ),
    )

    chunk_count = 0
    if raw_abstract:
        chunk_id = str(uuid.uuid4())
        conn.execute(
            """
            INSERT INTO chunks (id, paper_id, section_name, page_num, chunk_index, text)
            VALUES (?, ?, 'abstract', 1, 0, ?)
            """,
            (chunk_id, paper_id, raw_abstract),
        )
        conn.execute(
            "INSERT INTO chunks_fts (chunk_id, paper_id, text) VALUES (?, ?, ?)",
            (chunk_id, paper_id, raw_abstract),
        )
        chunk_count = 1

    conn.execute("UPDATE workspaces SET updated_at = ? WHERE id = ?", (now, workspace_id))
    paper_row = conn.execute("SELECT * FROM papers WHERE id = ?", (paper_id,)).fetchone()
    node = ensure_paper_canvas_node(conn, workspace_id, paper_row, pos_x, pos_y, chunk_count)
    return row_to_paper(paper_row), node, False


async def try_download_oa_pdf(
    oa_url: str | None,
    client: httpx.AsyncClient | None = None,
) -> tuple[bytes | None, str]:
    """Download an open-access PDF safely, returning (bytes, warning)."""
    if not oa_url:
        return None, ""
    try:
        if client is None:
            async with httpx.AsyncClient(
                timeout=15.0,
                follow_redirects=True,
                headers={"User-Agent": "RESEARCHGRAPH/0.2 (academic research tool)"},
            ) as owned:
                resp = await owned.get(oa_url)
        else:
            resp = await client.get(oa_url)

        if resp.status_code != 200:
            return None, f"OA PDF returned HTTP {resp.status_code}; stored abstract metadata instead."
        data = resp.content
        if not data or len(data) > settings.max_upload_bytes:
            return None, "OA PDF empty or exceeded size limit; stored abstract metadata instead."
        if not data.startswith(b"%PDF"):
            return None, "OA link did not serve a PDF binary; stored abstract metadata instead."
        return data, ""
    except httpx.HTTPError as exc:
        return None, f"Could not download OA PDF ({exc}); stored abstract metadata instead."
