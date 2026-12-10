import fitz
import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.database import init_db
from app.main import app


def _make_sample_pdf(title_text: str, body_text: str) -> bytes:
    doc = fitz.open()
    doc.set_metadata({"title": title_text, "author": "Ada Lovelace, Alan Turing"})
    page = doc.new_page()
    page.insert_text((72, 72), title_text, fontsize=16)
    page.insert_text((72, 110), "Abstract", fontsize=12)
    page.insert_text((72, 130), body_text, fontsize=11)
    page.insert_text((72, 180), "1. Introduction", fontsize=12)
    page.insert_text((72, 200), "Graph-based research synthesis helps track evidence across studies.", fontsize=11)
    data = doc.tobytes()
    doc.close()
    return data


@pytest.fixture()
def client(tmp_path, monkeypatch):
    db_path = tmp_path / "test_researchgraph.db"
    pdf_dir = tmp_path / "pdfs"
    monkeypatch.setattr(settings, "db_path", db_path)
    monkeypatch.setattr(settings, "pdf_dir", pdf_dir)
    init_db(db_path)
    with TestClient(app) as test_client:
        yield test_client


def test_workspace_and_canvas_crud(client: TestClient):
    # Default workspace auto-created on first list
    res = client.get("/api/workspaces")
    assert res.status_code == 200
    workspaces = res.json()
    assert len(workspaces) == 1
    ws_id = workspaces[0]["id"]

    # Create custom question & concept nodes
    q_res = client.post(
        f"/api/workspaces/{ws_id}/nodes",
        json={
            "node_type": "question",
            "title": "How do graph RAG systems reduce hallucinations?",
            "content": {"priority": "high"},
            "pos_x": 100,
            "pos_y": 100,
        },
    )
    assert q_res.status_code == 201
    q_node = q_res.json()

    c_res = client.post(
        f"/api/workspaces/{ws_id}/nodes",
        json={
            "node_type": "concept",
            "title": "Citation Grounding",
            "content": {"summary": "Linking claims to exact chunk IDs"},
            "pos_x": 420,
            "pos_y": 120,
        },
    )
    assert c_res.status_code == 201
    c_node = c_res.json()

    # Create evidence-backed edge with confidence
    e_res = client.post(
        f"/api/workspaces/{ws_id}/edges",
        json={
            "source_node_id": c_node["id"],
            "target_node_id": q_node["id"],
            "relation_type": "answers",
            "evidence_text": "Chunk-level citations constrain unverified statements.",
            "source_reference": "Demo Note p.1",
            "confidence": 0.9,
            "created_by": "user",
        },
    )
    assert e_res.status_code == 201
    edge = e_res.json()
    assert edge["confidence"] == 0.9
    assert edge["evidence_text"] == "Chunk-level citations constrain unverified statements."

    # Update node position
    patch_res = client.patch(f"/api/nodes/{q_node['id']}", json={"pos_x": 150, "pinned": True})
    assert patch_res.status_code == 200
    assert patch_res.json()["pos_x"] == 150
    assert patch_res.json()["pinned"] is True

    # Canvas state returns all nodes and edges
    canvas_res = client.get(f"/api/workspaces/{ws_id}/canvas")
    assert canvas_res.status_code == 200
    canvas = canvas_res.json()
    assert len(canvas["nodes"]) == 2
    assert len(canvas["edges"]) == 1


def test_optional_pdf_upload_and_deduplication(client: TestClient):
    ws_id = client.get("/api/workspaces").json()[0]["id"]
    pdf_bytes = _make_sample_pdf(
        "Evidence-Backed Knowledge Graphs",
        "This paper studies evidence-backed scientific knowledge graphs on consumer hardware.",
    )

    upload_res = client.post(
        f"/api/workspaces/{ws_id}/papers/upload",
        files={"file": ("paper.pdf", pdf_bytes, "application/pdf")},
        data={"pos_x": "300", "pos_y": "220"},
    )
    assert upload_res.status_code == 201
    payload = upload_res.json()
    assert payload["deduplicated"] is False
    assert payload["paper"]["title"] == "Evidence-Backed Knowledge Graphs"
    assert payload["paper"]["authors"] == ["Ada Lovelace", "Alan Turing"]
    assert payload["paper"]["source_type"] == "uploaded"
    assert payload["node"]["node_type"] == "paper"
    assert payload["node"]["pos_x"] == 300.0

    # Uploading identical PDF deduplicates cleanly
    dup_res = client.post(
        f"/api/workspaces/{ws_id}/papers/upload",
        files={"file": ("paper_copy.pdf", pdf_bytes, "application/pdf")},
    )
    assert dup_res.status_code == 201
    assert dup_res.json()["deduplicated"] is True

    # Paper detail includes parsed chunks
    paper_id = payload["paper"]["id"]
    detail_res = client.get(f"/api/papers/{paper_id}")
    assert detail_res.status_code == 200
    detail = detail_res.json()
    assert len(detail["chunks"]) >= 1
    assert "knowledge graphs" in detail["chunks"][0]["text"].lower()

    # PDF download works
    pdf_res = client.get(f"/api/papers/{paper_id}/pdf")
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"] == "application/pdf"
