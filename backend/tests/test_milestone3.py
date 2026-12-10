import json
import fitz
import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.database import init_db
from app.main import app


def _make_multipage_research_pdf() -> bytes:
    doc = fitz.open()
    doc.set_metadata({"title": "Cited Graph Retrieval Study", "author": "Ada Lovelace"})

    p1 = doc.new_page()
    p1.insert_text((72, 72), "Cited Graph Retrieval Study", fontsize=15)
    p1.insert_text((72, 105), "Abstract", fontsize=12)
    p1.insert_text(
        (72, 125),
        "We study citation-grounded graph retrieval for scientific question answering.",
        fontsize=10,
    )
    p1.insert_text((72, 165), "2. Methodology", fontsize=12)
    p1.insert_text(
        (72, 185),
        "We propose a dual-stage retrieval pipeline combining BM25 lexical matching with a graph encoder.",
        fontsize=10,
    )

    p2 = doc.new_page()
    p2.insert_text((72, 72), "3. Experiments and Results", fontsize=12)
    p2.insert_text(
        (72, 95),
        "The model is evaluated on the HotpotQA benchmark dataset and PubMedQA corpus.",
        fontsize=10,
    )
    p2.insert_text(
        (72, 120),
        "We measure F1 score, exact match, and latency in milliseconds.",
        fontsize=10,
    )
    p2.insert_text(
        (72, 145),
        "Our approach outperforms strong baselines and achieves 84.2% accuracy with 18% lower hallucination.",
        fontsize=10,
    )
    p2.insert_text((72, 185), "4. Discussion and Limitations", fontsize=12)
    p2.insert_text(
        (72, 205),
        "A key limitation is that our pipeline assumes clean English OCR text and cannot parse scanned figures.",
        fontsize=10,
    )

    data = doc.tobytes()
    doc.close()
    return data


@pytest.fixture()
def client(tmp_path, monkeypatch):
    db_path = tmp_path / "test_m3.db"
    pdf_dir = tmp_path / "pdfs"
    monkeypatch.setattr(settings, "db_path", db_path)
    monkeypatch.setattr(settings, "pdf_dir", pdf_dir)
    monkeypatch.setattr(settings, "llm_provider", None)
    monkeypatch.setattr(settings, "llm_api_key", None)
    init_db(db_path)
    with TestClient(app) as test_client:
        yield test_client


def test_local_on_demand_analysis_citations_and_cache(client: TestClient):
    ws_id = client.get("/api/workspaces").json()[0]["id"]
    pdf_bytes = _make_multipage_research_pdf()

    upload = client.post(
        f"/api/workspaces/{ws_id}/papers/upload",
        files={"file": ("study.pdf", pdf_bytes, "application/pdf")},
    )
    assert upload.status_code == 201
    paper_id = upload.json()["paper"]["id"]
    node_id = upload.json()["node"]["id"]

    # Manual/on-demand: not analyzed until Analyze Paper is called
    assert upload.json()["paper"]["extraction"] is None

    # Save researcher notes on node to verify analysis preserves them
    client.patch(
        f"/api/nodes/{node_id}",
        json={"content": {**upload.json()["node"]["content"], "body": "Important baseline paper"}},
    )

    res = client.post(f"/api/papers/{paper_id}/analyze")
    assert res.status_code == 200
    paper = res.json()
    assert paper["status"] == "analyzed"
    ext = paper["extraction"]
    assert ext is not None
    assert ext["mode"] == "local_heuristic"
    assert ext["needs_review"] is True
    assert "heuristic" in ext["disclaimer"].lower()

    chunk_map = {c["id"]: c for c in paper["chunks"]}
    for cat in ("methodology", "datasets", "metrics", "findings", "limitations"):
        assert len(ext[cat]) >= 1, f"Expected items for {cat}"
        for item in ext[cat]:
            assert item["is_heuristic"] is True
            assert len(item["citations"]) >= 1
            cit = item["citations"][0]
            assert cit["chunk_id"] in chunk_map
            assert cit["page_num"] == chunk_map[cit["chunk_id"]]["page_num"]
            assert cit["quote"][:30].lower() in chunk_map[cit["chunk_id"]]["text"].lower()

    # Check page provenance: methodology on p.1, limitations on p.2
    assert ext["methodology"][0]["citations"][0]["page_num"] == 1
    assert ext["limitations"][0]["citations"][0]["page_num"] == 2

    # Canvas node updated with analyzed flag while preserving researcher notes
    canvas = client.get(f"/api/workspaces/{ws_id}/canvas").json()
    p_node = next(n for n in canvas["nodes"] if n["id"] == node_id)
    assert p_node["content"]["analyzed"] is True
    assert p_node["content"]["body"] == "Important baseline paper"

    # Cached response on second call unless force=true
    res_cached = client.post(f"/api/papers/{paper_id}/analyze", json={"mode": "auto", "force": False})
    assert res_cached.status_code == 200
    assert res_cached.json()["extraction"]["analyzed_at"] == ext["analyzed_at"]


def test_abstract_only_and_missing_evidence_reporting(client: TestClient):
    from app.core.database import get_db
    from app.services.paper_ingestion import ingest_abstract_only_paper

    ws_id = client.get("/api/workspaces").json()[0]["id"]
    with get_db() as conn:
        paper_partial, _node1, _ = ingest_abstract_only_paper(
            conn,
            ws_id,
            {
                "title": "Abstract-Only Paper",
                "raw_abstract": "We propose a lightweight graph encoder that improves accuracy on SQuAD.",
                "doi": "10.1000/abs-only",
            },
            100.0,
            100.0,
        )
        paper_empty, _node2, _ = ingest_abstract_only_paper(
            conn,
            ws_id,
            {
                "title": "No-Text Paper",
                "raw_abstract": "",
                "doi": "10.1000/no-text",
            },
            200.0,
            100.0,
        )

    res1 = client.post(f"/api/papers/{paper_partial.id}/analyze")
    assert res1.status_code == 200
    ext1 = res1.json()["extraction"]
    assert ext1["analysis_depth"] == "abstract_only"
    assert "limitations" in ext1["unavailable_categories"]
    assert ext1["limitations"] == []

    res2 = client.post(f"/api/papers/{paper_empty.id}/analyze")
    assert res2.status_code == 200
    ext2 = res2.json()["extraction"]
    assert len(ext2["unavailable_categories"]) == 5
    assert "no parsed text" in ext2["warning"].lower()


def test_byok_llm_disabled_by_default_and_grounding_gate(client: TestClient, monkeypatch):
    ws_id = client.get("/api/workspaces").json()[0]["id"]
    pdf_bytes = _make_multipage_research_pdf()
    paper_id = client.post(
        f"/api/workspaces/{ws_id}/papers/upload",
        files={"file": ("llm_test.pdf", pdf_bytes, "application/pdf")},
    ).json()["paper"]["id"]

    # Explicit LLM mode fails cleanly when env vars are not set
    disabled_res = client.post(f"/api/papers/{paper_id}/analyze", json={"mode": "llm"})
    assert disabled_res.status_code == 400
    assert "disabled" in disabled_res.json()["detail"].lower()

    # Enable mocked BYOK LLM and verify fake chunk_ids are stripped while real ones pass
    secret_key = "test-secret-do-not-leak-12345"
    monkeypatch.setattr(settings, "llm_provider", "openai_compatible")
    monkeypatch.setattr(settings, "llm_api_key", secret_key)
    monkeypatch.setattr(settings, "llm_model", "mock-model")

    paper_detail = client.get(f"/api/papers/{paper_id}").json()
    real_chunk = paper_detail["chunks"][0]

    def mock_ok_handler(request: httpx.Request) -> httpx.Response:
        llm_payload = {
            "methodology": [
                {
                    "text": "Dual-stage retrieval with BM25 and graph encoder.",
                    "chunk_id": real_chunk["id"],
                    "quote": "dual-stage retrieval pipeline",
                },
                {
                    "text": "Hallucinated claim with non-existent chunk.",
                    "chunk_id": "nonexistent-chunk-id",
                    "quote": "invented quote",
                },
            ],
            "datasets": [],
            "metrics": [],
            "findings": [],
            "limitations": [],
        }
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": json.dumps(llm_payload)}}]},
        )

    from app.services import llm_client
    from app.services.analysis import paper_analyzer

    async def mocked_extract(chunks, analysis_depth):
        async with httpx.AsyncClient(transport=httpx.MockTransport(mock_ok_handler)) as c:
            return await llm_client.extract_with_llm(chunks, analysis_depth, client=c)

    monkeypatch.setattr(paper_analyzer, "extract_with_llm", mocked_extract)

    llm_res = client.post(f"/api/papers/{paper_id}/analyze", json={"mode": "llm", "force": True})
    assert llm_res.status_code == 200
    ext = llm_res.json()["extraction"]
    assert ext["mode"] == "llm"
    assert len(ext["methodology"]) == 1
    assert ext["methodology"][0]["citations"][0]["chunk_id"] == real_chunk["id"]
    assert secret_key not in json.dumps(llm_res.json())

    # Simulate 429 rate limit in auto mode -> safe fallback without leaking secret_key
    def mock_429_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": "rate limited"})

    async def mocked_429(chunks, analysis_depth):
        async with httpx.AsyncClient(transport=httpx.MockTransport(mock_429_handler)) as c:
            return await llm_client.extract_with_llm(chunks, analysis_depth, client=c)

    monkeypatch.setattr(paper_analyzer, "extract_with_llm", mocked_429)

    fallback_res = client.post(f"/api/papers/{paper_id}/analyze", json={"mode": "auto", "force": True})
    assert fallback_res.status_code == 200
    fb_ext = fallback_res.json()["extraction"]
    assert fb_ext["mode"] == "local_heuristic"
    assert "429" in fb_ext["warning"]
    assert secret_key not in json.dumps(fallback_res.json())
