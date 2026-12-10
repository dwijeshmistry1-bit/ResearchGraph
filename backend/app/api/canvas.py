from datetime import datetime, timezone
import json
import uuid
from fastapi import APIRouter, HTTPException, status

from app.core.database import get_db
from app.models.schemas import (
    CanvasEdgeCreate,
    CanvasEdgeOut,
    CanvasEdgeUpdate,
    CanvasNodeCreate,
    CanvasNodeOut,
    CanvasNodeUpdate,
    CanvasStateOut,
    ClusterOut,
    WorkspaceOut,
)


router = APIRouter(tags=["canvas"])


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def row_to_node(row) -> CanvasNodeOut:
    return CanvasNodeOut(
        id=row["id"],
        workspace_id=row["workspace_id"],
        node_type=row["node_type"],
        ref_id=row["ref_id"],
        title=row["title"],
        content=json.loads(row["content_json"] or "{}"),
        pos_x=row["pos_x"],
        pos_y=row["pos_y"],
        cluster_id=row["cluster_id"],
        pinned=bool(row["pinned"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def row_to_edge(row) -> CanvasEdgeOut:
    return CanvasEdgeOut(
        id=row["id"],
        workspace_id=row["workspace_id"],
        source_node_id=row["source_node_id"],
        target_node_id=row["target_node_id"],
        relation_type=row["relation_type"],
        weight=row["weight"],
        evidence_text=row["evidence_text"],
        evidence_chunk_id=row["evidence_chunk_id"],
        source_reference=row["source_reference"],
        confidence=row["confidence"],
        created_by=row["created_by"],
        created_at=row["created_at"],
    )


@router.get("/workspaces/{workspace_id}/canvas", response_model=CanvasStateOut)
def get_canvas_state(workspace_id: str) -> CanvasStateOut:
    with get_db() as conn:
        ws_row = conn.execute(
            "SELECT * FROM workspaces WHERE id = ?", (workspace_id,)
        ).fetchone()
        if not ws_row:
            raise HTTPException(status_code=404, detail="Workspace not found")

        node_rows = conn.execute(
            "SELECT * FROM canvas_nodes WHERE workspace_id = ? ORDER BY created_at ASC",
            (workspace_id,),
        ).fetchall()
        edge_rows = conn.execute(
            "SELECT * FROM canvas_edges WHERE workspace_id = ? ORDER BY created_at ASC",
            (workspace_id,),
        ).fetchall()
        cluster_rows = conn.execute(
            "SELECT * FROM clusters WHERE workspace_id = ? ORDER BY created_at ASC",
            (workspace_id,),
        ).fetchall()

    return CanvasStateOut(
        workspace=WorkspaceOut(
            id=ws_row["id"],
            name=ws_row["name"],
            description=ws_row["description"],
            created_at=ws_row["created_at"],
            updated_at=ws_row["updated_at"],
        ),
        nodes=[row_to_node(r) for r in node_rows],
        edges=[row_to_edge(r) for r in edge_rows],
        clusters=[
            ClusterOut(
                id=c["id"],
                workspace_id=c["workspace_id"],
                label=c["label"],
                summary=c["summary"],
                color=c["color"],
                created_at=c["created_at"],
            )
            for c in cluster_rows
        ],
    )


@router.post(
    "/workspaces/{workspace_id}/nodes",
    response_model=CanvasNodeOut,
    status_code=status.HTTP_201_CREATED,
)
def create_node(workspace_id: str, payload: CanvasNodeCreate) -> CanvasNodeOut:
    node_id = str(uuid.uuid4())
    now = _now_iso()
    with get_db() as conn:
        ws = conn.execute("SELECT id FROM workspaces WHERE id = ?", (workspace_id,)).fetchone()
        if not ws:
            raise HTTPException(status_code=404, detail="Workspace not found")

        conn.execute(
            """
            INSERT INTO canvas_nodes (
                id, workspace_id, node_type, ref_id, title, content_json,
                pos_x, pos_y, cluster_id, pinned, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                node_id,
                workspace_id,
                payload.node_type,
                payload.ref_id,
                payload.title.strip(),
                json.dumps(payload.content),
                payload.pos_x,
                payload.pos_y,
                payload.cluster_id,
                int(payload.pinned),
                now,
                now,
            ),
        )
        conn.execute("UPDATE workspaces SET updated_at = ? WHERE id = ?", (now, workspace_id))
        row = conn.execute("SELECT * FROM canvas_nodes WHERE id = ?", (node_id,)).fetchone()
    return row_to_node(row)


@router.patch("/nodes/{node_id}", response_model=CanvasNodeOut)
def update_node(node_id: str, payload: CanvasNodeUpdate) -> CanvasNodeOut:
    now = _now_iso()
    with get_db() as conn:
        existing = conn.execute("SELECT * FROM canvas_nodes WHERE id = ?", (node_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Node not found")

        updates: dict[str, object] = {"updated_at": now}
        if payload.title is not None:
            updates["title"] = payload.title.strip()
        if payload.content is not None:
            updates["content_json"] = json.dumps(payload.content)
        if payload.pos_x is not None:
            updates["pos_x"] = payload.pos_x
        if payload.pos_y is not None:
            updates["pos_y"] = payload.pos_y
        if payload.cluster_id is not None:
            updates["cluster_id"] = payload.cluster_id
        if payload.pinned is not None:
            updates["pinned"] = int(payload.pinned)

        set_clause = ", ".join(f"{col} = ?" for col in updates)
        params = list(updates.values()) + [node_id]
        conn.execute(f"UPDATE canvas_nodes SET {set_clause} WHERE id = ?", params)
        row = conn.execute("SELECT * FROM canvas_nodes WHERE id = ?", (node_id,)).fetchone()
    return row_to_node(row)


@router.delete("/nodes/{node_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_node(node_id: str) -> None:
    with get_db() as conn:
        cur = conn.execute("DELETE FROM canvas_nodes WHERE id = ?", (node_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Node not found")


@router.post(
    "/workspaces/{workspace_id}/edges",
    response_model=CanvasEdgeOut,
    status_code=status.HTTP_201_CREATED,
)
def create_edge(workspace_id: str, payload: CanvasEdgeCreate) -> CanvasEdgeOut:
    if payload.source_node_id == payload.target_node_id:
        raise HTTPException(status_code=400, detail="Self-loops are not allowed")

    edge_id = str(uuid.uuid4())
    now = _now_iso()
    with get_db() as conn:
        nodes = conn.execute(
            "SELECT id FROM canvas_nodes WHERE workspace_id = ? AND id IN (?, ?)",
            (workspace_id, payload.source_node_id, payload.target_node_id),
        ).fetchall()
        if len(nodes) != 2:
            raise HTTPException(status_code=404, detail="Source or target node not found in workspace")

        conn.execute(
            """
            INSERT INTO canvas_edges (
                id, workspace_id, source_node_id, target_node_id, relation_type,
                weight, evidence_text, evidence_chunk_id, source_reference,
                confidence, created_by, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                edge_id,
                workspace_id,
                payload.source_node_id,
                payload.target_node_id,
                payload.relation_type,
                payload.weight,
                payload.evidence_text.strip(),
                payload.evidence_chunk_id,
                payload.source_reference.strip(),
                payload.confidence,
                payload.created_by,
                now,
            ),
        )
        row = conn.execute("SELECT * FROM canvas_edges WHERE id = ?", (edge_id,)).fetchone()
    return row_to_edge(row)


@router.patch("/edges/{edge_id}", response_model=CanvasEdgeOut)
def update_edge(edge_id: str, payload: CanvasEdgeUpdate) -> CanvasEdgeOut:
    with get_db() as conn:
        existing = conn.execute("SELECT * FROM canvas_edges WHERE id = ?", (edge_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Edge not found")

        updates: dict[str, object] = {}
        if payload.relation_type is not None:
            updates["relation_type"] = payload.relation_type
        if payload.weight is not None:
            updates["weight"] = payload.weight
        if payload.evidence_text is not None:
            updates["evidence_text"] = payload.evidence_text.strip()
        if payload.evidence_chunk_id is not None:
            updates["evidence_chunk_id"] = payload.evidence_chunk_id
        if payload.source_reference is not None:
            updates["source_reference"] = payload.source_reference.strip()
        if payload.confidence is not None:
            updates["confidence"] = payload.confidence

        if updates:
            set_clause = ", ".join(f"{col} = ?" for col in updates)
            params = list(updates.values()) + [edge_id]
            conn.execute(f"UPDATE canvas_edges SET {set_clause} WHERE id = ?", params)

        row = conn.execute("SELECT * FROM canvas_edges WHERE id = ?", (edge_id,)).fetchone()
    return row_to_edge(row)


@router.delete("/edges/{edge_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_edge(edge_id: str) -> None:
    with get_db() as conn:
        cur = conn.execute("DELETE FROM canvas_edges WHERE id = ?", (edge_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Edge not found")
