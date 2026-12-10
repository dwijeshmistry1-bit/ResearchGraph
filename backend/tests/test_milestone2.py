import fitz
import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.database import init_db
from app.main import app
from app.services.sources import arxiv, openalex, semantic_scholar


def _make_sample_pdf(title_text: str, body_text: str) -> bytes:
    doc = fitz.open()
    doc.set_metadata({"title": title_text, "author": "Grace Hopper"})
    page = doc.new_page()
    page.insert_text((72, 72), title_text, fontsize=16)
    page.insert_text((72, 110), "Abstract", fontsize=12)
    page.insert_text((72, 130), body_text, fontsize=11)
    data = doc.tobytes()
    doc.close()
    return data


OPENALEX_SAMPLE = {
    "results": [
        {
            "id": "https://openalex.org/W1001",
            "doi": "https://doi.org/10.1000/graphrag-1",
            "title": "Graph Retrieval Augmented Generation for Scientific Literature",
            "publication_year": 2024,
            "cited_by_count": 84,
            "authorships": [{"author": {"display_name": "Alice Researcher"}}],
            "primary_location": {
                "source": {"display_name": "ACL"},
                "landing_page_url": "https://example.org/graphrag-1",
            },
            "best_oa_location": {"pdf_url": "https://example.org/graphrag-1.pdf"},
            "open_access": {"oa_url": "https://example.org/graphrag-1.pdf"},
            "abstract_inverted_index": {
                "Graph": [0],
                "retrieval": [1],
                "reduces": [2],
                "hallucinations": [3],
                "in": [4],
                "scientific": [5],
                "QA.": [6],
            },
        },
        {
            "id": "https://openalex.org/W1002",
            "doi": None,
            "title": "Unrelated Quantum Chemistry Survey",
            "publication_year": 2018,
            "cited_by_count": 5,
            "authorships": [],
            "primary_location": {},
            "best_oa_location": {},
            "open_access": {},
            "abstract_inverted_index": None,  # missing abstract edge case
        },
    ]
}

ARXIV_SAMPLE_XML = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <id>http://arxiv.org/abs/2402.01234v1</id>
    <published>2024-02-05T00:00:00Z</published>
    <title>Graph Retrieval Augmented Generation for Scientific Literature</title>
    <summary>Extended arXiv preprint showing citation grounding with graph retrieval reduces hallucinations.</summary>
    <author><name>Alice Researcher</name></author>
    <link title="pdf" href="https://arxiv.org/pdf/2402.01234.pdf" rel="related" type="application/pdf"/>
  </entry>
  <entry>
    <id>http://arxiv.org/abs/2403.09999v1</id>
    <published>2024-03-10T00:00:00Z</published>
    <title>Citation Graphs for Scientific Discovery</title>
    <summary>We build citation graphs to organize literature.</summary>
    <author><name>Bob Scientist</name></author>
    <link title="pdf" href="https://arxiv.org/pdf/2403.09999.pdf" rel="related" type="application/pdf"/>
  </entry>
</feed>
"""


@pytest.fixture()
def client(tmp_path, monkeypatch):
    db_path = tmp_path / "test_m2.db"
    pdf_dir = tmp_path / "pdfs"
    monkeypatch.setattr(settings, "db_path", db_path)
    monkeypatch.setattr(settings, "pdf_dir", pdf_dir)
    init_db(db_path)
    with TestClient(app) as test_client:
        yield test_client


def _install_mock_sources(monkeypatch, s2_rate_limited: bool = True, call_counter: dict | None = None):
    def oa_handler(request: httpx.Request) -> httpx.Response:
        if call_counter is not None:
            call_counter["openalex"] = call_counter.get("openalex", 0) + 1
        return httpx.Response(200, json=OPENALEX_SAMPLE)

    def s2_handler(request: httpx.Request) -> httpx.Response:
        if call_counter is not None:
            call_counter["s2"] = call_counter.get("s2", 0) + 1
        if s2_rate_limited:
            return httpx.Response(429, json={"message": "Too Many Requests"})
        return httpx.Response(200, json={"data": []})

    def arxiv_handler(request: httpx.Request) -> httpx.Response:
        if call_counter is not None:
            call_counter["arxiv"] = call_counter.get("arxiv", 0) + 1
        return httpx.Response(200, text=ARXIV_SAMPLE_XML)

    async def mock_oa(query, max_results=8, use_cache=True):
        async with httpx.AsyncClient(transport=httpx.MockTransport(oa_handler)) as c:
            return await openalex.search_openalex(query, max_results, use_cache, client=c)

    async def mock_s2(query, max_results=8, use_cache=True):
        async with httpx.AsyncClient(transport=httpx.MockTransport(s2_handler)) as c:
            return await semantic_scholar.search_semantic_scholar(query, max_results, use_cache, client=c)

    async def mock_ax(query, max_results=8, use_cache=True):
        async with httpx.AsyncClient(transport=httpx.MockTransport(arxiv_handler)) as c:
            return await arxiv.search_arxiv(query, max_results, use_cache, client=c)

    from app.services import discovery_service

    monkeypatch.setitem(discovery_service.SOURCE_DISPATCH, "openalex", mock_oa)
    monkeypatch.setitem(discovery_service.SOURCE_DISPATCH, "semantic_scholar", mock_s2)
    monkeypatch.setitem(discovery_service.SOURCE_DISPATCH, "arxiv", mock_ax)


def test_discovery_dedup_partial_failure_and_caching(client: TestClient, monkeypatch):
    calls: dict[str, int] = {}
    _install_mock_sources(monkeypatch, s2_rate_limited=True, call_counter=calls)

    ws_id = client.get("/api/workspaces").json()[0]["id"]
    res = client.post(
        f"/api/workspaces/{ws_id}/discover",
        json={"query": "How do graph retrieval systems reduce hallucinations?"},
    )
    assert res.status_code == 200
    run = res.json()

    # S2 rate-limited gracefully, OpenAlex + arXiv succeeded -> partial status
    assert run["status"] == "partial"
    status_by_src = {s["source"]: s for s in run["source_statuses"]}
    assert status_by_src["semantic_scholar"]["status"] == "rate_limited"
    assert status_by_src["openalex"]["status"] == "ok"
    assert status_by_src["arxiv"]["status"] == "ok"

    # 2 OpenAlex + 2 arXiv with 1 shared title -> 3 deduplicated candidates
    assert run["result_count"] == 3
    top = run["candidates"][0]
    assert "Graph Retrieval Augmented Generation" in top["title"]
    assert set(top["sources_found"]) == {"openalex", "arxiv"}
    assert top["doi"] == "10.1000/graphrag-1"
    assert top["arxiv_id"] == "2402.01234"
    assert top["relevance_score"] > run["candidates"][-1]["relevance_score"]

    # Nothing automatically added to canvas yet (researcher control!)
    canvas = client.get(f"/api/workspaces/{ws_id}/canvas").json()
    assert len(canvas["nodes"]) == 0

    # Repeat search uses SQLite api_cache for OpenAlex and arXiv (call counts stay at 1)
    res2 = client.post(
        f"/api/workspaces/{ws_id}/discover",
        json={"query": "How do graph retrieval systems reduce hallucinations?"},
    )
    assert res2.status_code == 200
    assert calls["openalex"] == 1
    assert calls["arxiv"] == 1
    statuses2 = {s["source"]: s["status"] for s in res2.json()["source_statuses"]}
    assert statuses2["openalex"] == "cached"
    assert statuses2["arxiv"] == "cached"


def test_researcher_review_dismiss_and_selective_import(client: TestClient, monkeypatch):
    _install_mock_sources(monkeypatch, s2_rate_limited=False)
    ws_id = client.get("/api/workspaces").json()[0]["id"]

    # Create a question node to link discovered papers against
    q_node = client.post(
        f"/api/workspaces/{ws_id}/nodes",
        json={"node_type": "question", "title": "How does graph retrieval reduce hallucinations?"},
    ).json()

    run = client.post(
        f"/api/workspaces/{ws_id}/discover",
        json={
            "query": "graph retrieval hallucinations",
            "question_node_id": q_node["id"],
        },
    ).json()
    assert len(run["candidates"]) == 3

    # Dismiss irrelevant candidate
    irrelevant = run["candidates"][-1]
    dismiss_res = client.post(f"/api/discovery/candidates/{irrelevant['id']}/dismiss")
    assert dismiss_res.status_code == 200
    assert dismiss_res.json()["review_status"] == "dismissed"

    # Mock OA PDF download: succeed for first candidate, fail for second (graceful abstract fallback)
    pdf_bytes = _make_sample_pdf(
        "Graph Retrieval Augmented Generation for Scientific Literature",
        "Full text abstract extracted from OA PDF.",
    )

    async def mock_oa_download(oa_url, client=None):
        if oa_url and "graphrag-1" in oa_url:
            return pdf_bytes, ""
        return None, "OA PDF returned HTTP 403; stored abstract metadata instead."

    from app.services import discovery_service

    monkeypatch.setattr(discovery_service, "try_download_oa_pdf", mock_oa_download)

    selected_ids = [run["candidates"][0]["id"], run["candidates"][1]["id"]]
    imp_res = client.post(
        f"/api/discovery/{run['id']}/import",
        json={
            "candidate_ids": selected_ids,
            "fetch_oa_pdf": True,
            "connect_to_question": True,
        },
    )
    assert imp_res.status_code == 200
    imported = imp_res.json()
    assert len(imported["imported"]) == 2
    assert len(imported["edges_created"]) == 2

    first_paper = imported["imported"][0]["paper"]
    second_paper = imported["imported"][1]["paper"]
    assert first_paper["analysis_depth"] == "full_text"
    assert imported["imported"][0]["pdf_fetched"] is True
    assert second_paper["analysis_depth"] == "abstract_only"
    assert "403" in imported["imported"][1]["warning"]

    # Canvas now has 1 question node + 2 selected paper nodes + 2 evidence edges
    canvas = client.get(f"/api/workspaces/{ws_id}/canvas").json()
    assert len(canvas["nodes"]) == 3
    assert len(canvas["edges"]) == 2
    assert canvas["edges"][0]["created_by"] == "agent"
    assert canvas["edges"][0]["confidence"] is not None

    # Latest discovery session persists added/dismissed review statuses
    latest = client.get(f"/api/workspaces/{ws_id}/discovery/latest").json()
    statuses = {c["id"]: c["review_status"] for c in latest["candidates"]}
    assert statuses[irrelevant["id"]] == "dismissed"
    assert statuses[selected_ids[0]] == "added"
    assert statuses[selected_ids[1]] == "added"
