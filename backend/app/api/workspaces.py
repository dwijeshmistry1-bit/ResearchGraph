from datetime import datetime, timezone
import uuid
from fastapi import APIRouter, HTTPException, status

from app.core.database import get_db
from app.models.schemas import WorkspaceCreate, WorkspaceOut


router = APIRouter(prefix="/workspaces", tags=["workspaces"])


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _row_to_workspace(row) -> WorkspaceOut:
    return WorkspaceOut(
        id=row["id"],
        name=row["name"],
        description=row["description"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


@router.get("", response_model=list[WorkspaceOut])
def list_workspaces() -> list[WorkspaceOut]:
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM workspaces ORDER BY updated_at DESC"
        ).fetchall()
        if not rows:
            ws_id = str(uuid.uuid4())
            now = _now_iso()
            conn.execute(
                "INSERT INTO workspaces (id, name, description, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                (ws_id, "Default Research Canvas", "Primary research graph workspace", now, now),
            )
            rows = conn.execute(
                "SELECT * FROM workspaces ORDER BY updated_at DESC"
            ).fetchall()
        return [_row_to_workspace(r) for r in rows]


@router.post("", response_model=WorkspaceOut, status_code=status.HTTP_201_CREATED)
def create_workspace(payload: WorkspaceCreate) -> WorkspaceOut:
    ws_id = str(uuid.uuid4())
    now = _now_iso()
    with get_db() as conn:
        conn.execute(
            "INSERT INTO workspaces (id, name, description, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (ws_id, payload.name.strip(), payload.description.strip(), now, now),
        )
        row = conn.execute("SELECT * FROM workspaces WHERE id = ?", (ws_id,)).fetchone()
    return _row_to_workspace(row)


@router.delete("/{workspace_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_workspace(workspace_id: str) -> None:
    with get_db() as conn:
        cur = conn.execute("DELETE FROM workspaces WHERE id = ?", (workspace_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Workspace not found")
