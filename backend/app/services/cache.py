from datetime import datetime, timedelta, timezone
import hashlib
import json
from typing import Any

from app.core.database import get_db


def make_cache_key(namespace: str, payload: dict[str, Any]) -> str:
    serialized = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(f"{namespace}:{serialized}".encode("utf-8")).hexdigest()
    return f"{namespace}:{digest}"


def get_cached_json(cache_key: str) -> Any | None:
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_db() as conn:
        row = conn.execute(
            "SELECT payload_json, expires_at FROM api_cache WHERE cache_key = ?",
            (cache_key,),
        ).fetchone()
        if not row:
            return None
        if row["expires_at"] and row["expires_at"] < now_iso:
            conn.execute("DELETE FROM api_cache WHERE cache_key = ?", (cache_key,))
            return None
        return json.loads(row["payload_json"])


def set_cached_json(
    cache_key: str,
    namespace: str,
    payload: Any,
    ttl_hours: int = 24,
) -> None:
    now = datetime.now(timezone.utc)
    expires_at = (now + timedelta(hours=ttl_hours)).isoformat() if ttl_hours > 0 else None
    with get_db() as conn:
        conn.execute(
            """
            INSERT INTO api_cache (cache_key, namespace, payload_json, created_at, expires_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(cache_key) DO UPDATE SET
                payload_json = excluded.payload_json,
                created_at = excluded.created_at,
                expires_at = excluded.expires_at
            """,
            (cache_key, namespace, json.dumps(payload), now.isoformat(), expires_at),
        )
