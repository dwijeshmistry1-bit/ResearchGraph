import asyncio
from datetime import datetime, timezone
import json
import uuid
import httpx
from fastapi import HTTPException

from app.api.canvas import row_to_edge
from app.core.database import get_db
from app.models.schemas import (
    CanvasEdgeOut,
    DiscoveryCandidateOut,
    DiscoveryImportItemOut,
    DiscoveryImportRequest,
    DiscoveryImportResponse,
    DiscoveryRequest,
    DiscoveryRunOut,
    SourceStatusOut,
)
from app.services.paper_ingestion import (
    ensure_paper_canvas_node,
    find_existing_discovered_paper,
    ingest_abstract_only_paper,
    ingest_pdf_paper,
    row_to_paper,
    try_download_oa_pdf,
)
from app.services.sources.arxiv import search_arxiv
from app.services.sources.base import RawPaperCandidate, SourceFetchResult
from app.services.sources.dedup_ranker import deduplicate_and_rank
from app.services.sources.openalex import search_openalex
from app.services.sources.semantic_scholar import search_semantic_scholar


SOURCE_DISPATCH = {
    "openalex": search_openalex,
    "semantic_scholar": search_semantic_scholar,
    "arxiv": search_arxiv,
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _row_to_candidate(row) -> DiscoveryCandidateOut:
    return DiscoveryCandidateOut(
        id=row["id"],
        run_id=row["run_id"],
        doi=row["doi"],
        arxiv_id=row["arxiv_id"],
        s2_id=row["s2_id"],
        openalex_id=row["openalex_id"],
        title=row["title"],
        authors=json.loads(row["authors_json"] or "[]"),
        year=row["year"],
        venue=row["venue"] or "",
        citation_count=row["citation_count"] or 0,
        oa_url=row["oa_url"],
        landing_url=row["landing_url"],
        raw_abstract=row["raw_abstract"] or "",
        sources_found=json.loads(row["sources_found_json"] or "[]"),
        relevance_score=row["relevance_score"],
        match_reasons=json.loads(row["match_reasons_json"] or "[]"),
        review_status=row["review_status"],
        imported_paper_id=row["imported_paper_id"],
    )


def _row_to_run(run_row, candidate_rows) -> DiscoveryRunOut:
    statuses = [SourceStatusOut(**s) for s in json.loads(run_row["source_statuses_json"] or "[]")]
    return DiscoveryRunOut(
        id=run_row["id"],
        workspace_id=run_row["workspace_id"],
        question_node_id=run_row["question_node_id"],
        query_prompt=run_row["query_prompt"],
        sources=json.loads(run_row["sources_json"] or "[]"),
        source_statuses=statuses,
        result_count=run_row["result_count"],
        status=run_row["status"],
        created_at=run_row["created_at"],
        candidates=[_row_to_candidate(c) for c in candidate_rows],
    )


async def run_discovery(workspace_id: str, payload: DiscoveryRequest) -> DiscoveryRunOut:
    with get_db() as conn:
        ws = conn.execute("SELECT id FROM workspaces WHERE id = ?", (workspace_id,)).fetchone()
        if not ws:
            raise HTTPException(status_code=404, detail="Workspace not found")
        if payload.question_node_id:
            q_node = conn.execute(
                "SELECT id FROM canvas_nodes WHERE id = ? AND workspace_id = ?",
                (payload.question_node_id, workspace_id),
            ).fetchone()
            if not q_node:
                raise HTTPException(status_code=404, detail="Linked question node not found")

    tasks = [
        SOURCE_DISPATCH[src](payload.query, payload.max_per_source, payload.use_cache)
        for src in payload.sources
        if src in SOURCE_DISPATCH
    ]
    fetch_results: list[SourceFetchResult] = await asyncio.gather(*tasks)

    all_raw: list[RawPaperCandidate] = []
    statuses: list[dict] = []
    for res in fetch_results:
        all_raw.extend(res.candidates)
        statuses.append(
            {
                "source": res.source,
                "status": res.status,
                "count": len(res.candidates),
                "message": res.message,
            }
        )

    ranked = deduplicate_and_rank(all_raw, payload.query)

    ok_sources = sum(1 for r in fetch_results if r.status in ("ok", "cached"))
    if ok_sources == 0:
        run_status = "failed"
    elif ok_sources < len(fetch_results):
        run_status = "partial"
    else:
        run_status = "completed"

    run_id = str(uuid.uuid4())
    now = _now_iso()

    with get_db() as conn:
        conn.execute(
            """
            INSERT INTO discovery_runs (
                id, workspace_id, question_node_id, query_prompt,
                sources_json, source_statuses_json, result_count, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                workspace_id,
                payload.question_node_id,
                payload.query.strip(),
                json.dumps(payload.sources),
                json.dumps(statuses),
                len(ranked),
                run_status,
                now,
            ),
        )

        for item in ranked:
            cand_id = str(uuid.uuid4())
            conn.execute(
                """
                INSERT INTO discovery_candidates (
                    id, run_id, workspace_id, dedup_key,
                    doi, arxiv_id, s2_id, openalex_id,
                    title, authors_json, year, venue, citation_count,
                    oa_url, landing_url, raw_abstract,
                    sources_found_json, relevance_score, match_reasons_json,
                    review_status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)
                """,
                (
                    cand_id,
                    run_id,
                    workspace_id,
                    item.dedup_key,
                    item.doi,
                    item.arxiv_id,
                    item.s2_id,
                    item.openalex_id,
                    item.title,
                    json.dumps(item.authors),
                    item.year,
                    item.venue,
                    item.citation_count,
                    item.oa_url,
                    item.landing_url,
                    item.raw_abstract,
                    json.dumps(item.sources_found),
                    item.relevance_score,
                    json.dumps(item.match_reasons),
                    now,
                ),
            )

        run_row = conn.execute("SELECT * FROM discovery_runs WHERE id = ?", (run_id,)).fetchone()
        cand_rows = conn.execute(
            "SELECT * FROM discovery_candidates WHERE run_id = ? ORDER BY relevance_score DESC, citation_count DESC",
            (run_id,),
        ).fetchall()

    return _row_to_run(run_row, cand_rows)


def get_latest_discovery_run(workspace_id: str) -> DiscoveryRunOut | None:
    with get_db() as conn:
        run_row = conn.execute(
            "SELECT * FROM discovery_runs WHERE workspace_id = ? ORDER BY created_at DESC LIMIT 1",
            (workspace_id,),
        ).fetchone()
        if not run_row:
            return None
        cand_rows = conn.execute(
            "SELECT * FROM discovery_candidates WHERE run_id = ? ORDER BY relevance_score DESC, citation_count DESC",
            (run_row["id"],),
        ).fetchall()
    return _row_to_run(run_row, cand_rows)


def dismiss_candidate(candidate_id: str) -> DiscoveryCandidateOut:
    with get_db() as conn:
        existing = conn.execute(
            "SELECT * FROM discovery_candidates WHERE id = ?", (candidate_id,)
        ).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Discovery candidate not found")
        conn.execute(
            "UPDATE discovery_candidates SET review_status = 'dismissed' WHERE id = ?",
            (candidate_id,),
        )
        updated = conn.execute(
            "SELECT * FROM discovery_candidates WHERE id = ?", (candidate_id,)
        ).fetchone()
    return _row_to_candidate(updated)


async def import_candidates_to_canvas(
    run_id: str,
    payload: DiscoveryImportRequest,
    oa_client: httpx.AsyncClient | None = None,
) -> DiscoveryImportResponse:
    with get_db() as conn:
        run_row = conn.execute("SELECT * FROM discovery_runs WHERE id = ?", (run_id,)).fetchone()
        if not run_row:
            raise HTTPException(status_code=404, detail="Discovery run not found")

        placeholders = ",".join("?" for _ in payload.candidate_ids)
        fetched_rows = conn.execute(
            f"SELECT * FROM discovery_candidates WHERE run_id = ? AND id IN ({placeholders})",
            [run_id, *payload.candidate_ids],
        ).fetchall()
        cand_by_id = {r["id"]: r for r in fetched_rows}
        cand_rows = [cand_by_id[cid] for cid in payload.candidate_ids if cid in cand_by_id]
        if not cand_rows:
            raise HTTPException(status_code=404, detail="No matching candidates found for run")

        workspace_id = run_row["workspace_id"]
        question_node_id = run_row["question_node_id"]
        existing_node_count = conn.execute(
            "SELECT COUNT(*) FROM canvas_nodes WHERE workspace_id = ?", (workspace_id,)
        ).fetchone()[0]

        q_pos = None
        if question_node_id:
            q_row = conn.execute(
                "SELECT pos_x, pos_y FROM canvas_nodes WHERE id = ? AND workspace_id = ?",
                (question_node_id, workspace_id),
            ).fetchone()
            if q_row:
                q_pos = (q_row["pos_x"], q_row["pos_y"])

    # Fetch OA PDFs outside DB lock if requested
    pdf_downloads: dict[str, tuple[bytes | None, str]] = {}
    if payload.fetch_oa_pdf:
        for idx, c in enumerate(cand_rows):
            if c["oa_url"]:
                pdf_downloads[c["id"]] = await try_download_oa_pdf(c["oa_url"], client=oa_client)

    imported_items: list[DiscoveryImportItemOut] = []
    edges_created: list[CanvasEdgeOut] = []

    with get_db() as conn:
        for idx, c in enumerate(cand_rows):
            base_x = (q_pos[0] + 340.0) if q_pos else 180.0
            base_y = (q_pos[1] - 80.0 + idx * 140.0) if q_pos else (140.0 + (existing_node_count + idx) * 90.0)
            pos_x = base_x + (idx % 2) * 280.0
            pos_y = base_y

            authors = json.loads(c["authors_json"] or "[]")
            meta = {
                "title": c["title"],
                "authors": authors,
                "year": c["year"],
                "venue": c["venue"],
                "citation_count": c["citation_count"],
                "doi": c["doi"],
                "arxiv_id": c["arxiv_id"],
                "s2_id": c["s2_id"],
                "openalex_id": c["openalex_id"],
                "oa_url": c["oa_url"],
                "raw_abstract": c["raw_abstract"],
            }

            pdf_bytes, warning = pdf_downloads.get(c["id"], (None, ""))
            pdf_fetched = False

            existing_paper = find_existing_discovered_paper(
                conn,
                workspace_id,
                c["doi"],
                c["arxiv_id"],
                c["s2_id"],
                c["openalex_id"],
                c["title"],
            )
            if existing_paper:
                chunk_count = conn.execute(
                    "SELECT COUNT(*) FROM chunks WHERE paper_id = ?", (existing_paper["id"],)
                ).fetchone()[0]
                node = ensure_paper_canvas_node(conn, workspace_id, existing_paper, pos_x, pos_y, chunk_count)
                paper_out = row_to_paper(existing_paper)
                deduplicated = True
            elif pdf_bytes is not None:
                try:
                    paper_out, node, deduplicated = ingest_pdf_paper(
                        conn,
                        workspace_id,
                        pdf_bytes,
                        f"{c['arxiv_id'] or c['id']}.pdf",
                        pos_x=pos_x,
                        pos_y=pos_y,
                        source_type="discovered",
                        metadata_overrides=meta,
                    )
                    pdf_fetched = True
                except Exception as exc:
                    warning = f"OA PDF parse failed ({exc}); stored abstract metadata instead."
                    paper_out, node, deduplicated = ingest_abstract_only_paper(
                        conn, workspace_id, meta, pos_x, pos_y
                    )
            else:
                paper_out, node, deduplicated = ingest_abstract_only_paper(
                    conn, workspace_id, meta, pos_x, pos_y
                )

            conn.execute(
                "UPDATE discovery_candidates SET review_status = 'added', imported_paper_id = ? WHERE id = ?",
                (paper_out.id, c["id"]),
            )

            if payload.connect_to_question and question_node_id and q_pos:
                existing_edge = conn.execute(
                    """
                    SELECT * FROM canvas_edges
                    WHERE workspace_id = ? AND source_node_id = ? AND target_node_id = ?
                    """,
                    (workspace_id, node.id, question_node_id),
                ).fetchone()
                if not existing_edge:
                    edge_id = str(uuid.uuid4())
                    reasons = "; ".join(json.loads(c["match_reasons_json"] or "[]"))
                    sources_str = ", ".join(json.loads(c["sources_found_json"] or "[]"))
                    conn.execute(
                        """
                        INSERT INTO canvas_edges (
                            id, workspace_id, source_node_id, target_node_id, relation_type,
                            weight, evidence_text, source_reference, confidence, created_by, created_at
                        ) VALUES (?, ?, ?, ?, 'related_to', ?, ?, ?, ?, 'agent', ?)
                        """,
                        (
                            edge_id,
                            workspace_id,
                            node.id,
                            question_node_id,
                            c["relevance_score"],
                            reasons or "Matched discovery query",
                            f"Discovery ({sources_str})",
                            c["relevance_score"],
                            _now_iso(),
                        ),
                    )
                    edge_row = conn.execute(
                        "SELECT * FROM canvas_edges WHERE id = ?", (edge_id,)
                    ).fetchone()
                    edges_created.append(row_to_edge(edge_row))

            imported_items.append(
                DiscoveryImportItemOut(
                    candidate_id=c["id"],
                    paper=paper_out,
                    node=node,
                    deduplicated=deduplicated,
                    pdf_fetched=pdf_fetched,
                    warning=warning,
                )
            )

    return DiscoveryImportResponse(imported=imported_items, edges_created=edges_created)
