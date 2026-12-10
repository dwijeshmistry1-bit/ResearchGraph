import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from app.core.config import settings


SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;
PRAGMA synchronous = NORMAL;

CREATE TABLE IF NOT EXISTS workspaces (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS clusters (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    label TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    color TEXT NOT NULL DEFAULT '#6366f1',
    created_at TEXT NOT NULL,
    FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS papers (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    source_type TEXT NOT NULL CHECK (source_type IN ('discovered', 'uploaded')),
    analysis_depth TEXT NOT NULL DEFAULT 'full_text' CHECK (analysis_depth IN ('full_text', 'abstract_only')),
    doi TEXT,
    arxiv_id TEXT,
    s2_id TEXT,
    openalex_id TEXT,
    file_hash TEXT,
    pdf_path TEXT,
    oa_url TEXT,
    title TEXT NOT NULL,
    authors_json TEXT NOT NULL DEFAULT '[]',
    year INTEGER,
    venue TEXT NOT NULL DEFAULT '',
    citation_count INTEGER DEFAULT 0,
    page_count INTEGER DEFAULT 0,
    raw_abstract TEXT NOT NULL DEFAULT '',
    extraction_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'parsed' CHECK (status IN ('queued', 'parsed', 'analyzed', 'failed')),
    created_at TEXT NOT NULL,
    FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_papers_workspace_hash ON papers(workspace_id, file_hash);

CREATE TABLE IF NOT EXISTS chunks (
    id TEXT PRIMARY KEY,
    paper_id TEXT NOT NULL,
    section_name TEXT NOT NULL DEFAULT 'body',
    page_num INTEGER NOT NULL,
    chunk_index INTEGER NOT NULL,
    text TEXT NOT NULL,
    embedding_blob BLOB,
    FOREIGN KEY (paper_id) REFERENCES papers(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_chunks_paper ON chunks(paper_id, page_num, chunk_index);

CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
    chunk_id UNINDEXED,
    paper_id UNINDEXED,
    text
);

CREATE TABLE IF NOT EXISTS canvas_nodes (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    node_type TEXT NOT NULL CHECK (node_type IN ('paper', 'question', 'concept', 'note', 'insight', 'cluster')),
    ref_id TEXT,
    title TEXT NOT NULL,
    content_json TEXT NOT NULL DEFAULT '{}',
    pos_x REAL NOT NULL DEFAULT 0.0,
    pos_y REAL NOT NULL DEFAULT 0.0,
    cluster_id TEXT,
    pinned INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_nodes_workspace ON canvas_nodes(workspace_id);

CREATE TABLE IF NOT EXISTS canvas_edges (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    source_node_id TEXT NOT NULL,
    target_node_id TEXT NOT NULL,
    relation_type TEXT NOT NULL DEFAULT 'related_to'
        CHECK (relation_type IN ('supports', 'contradicts', 'extends', 'answers', 'mentions', 'uses_method', 'related_to')),
    weight REAL NOT NULL DEFAULT 1.0,
    evidence_text TEXT NOT NULL DEFAULT '',
    evidence_chunk_id TEXT,
    source_reference TEXT NOT NULL DEFAULT '',
    confidence REAL,
    created_by TEXT NOT NULL DEFAULT 'user' CHECK (created_by IN ('user', 'agent')),
    created_at TEXT NOT NULL,
    FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE,
    FOREIGN KEY (source_node_id) REFERENCES canvas_nodes(id) ON DELETE CASCADE,
    FOREIGN KEY (target_node_id) REFERENCES canvas_nodes(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_edges_workspace ON canvas_edges(workspace_id);

-- Generic response/API cache to conserve free-tier LLM and academic API credits
CREATE TABLE IF NOT EXISTS api_cache (
    cache_key TEXT PRIMARY KEY,
    namespace TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT
);

CREATE TABLE IF NOT EXISTS discovery_runs (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    question_node_id TEXT,
    query_prompt TEXT NOT NULL,
    sources_json TEXT NOT NULL DEFAULT '[]',
    source_statuses_json TEXT NOT NULL DEFAULT '[]',
    result_count INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'completed' CHECK (status IN ('running', 'completed', 'partial', 'failed')),
    created_at TEXT NOT NULL,
    FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS discovery_candidates (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    workspace_id TEXT NOT NULL,
    dedup_key TEXT NOT NULL,
    doi TEXT,
    arxiv_id TEXT,
    s2_id TEXT,
    openalex_id TEXT,
    title TEXT NOT NULL,
    authors_json TEXT NOT NULL DEFAULT '[]',
    year INTEGER,
    venue TEXT NOT NULL DEFAULT '',
    citation_count INTEGER NOT NULL DEFAULT 0,
    oa_url TEXT,
    landing_url TEXT,
    raw_abstract TEXT NOT NULL DEFAULT '',
    sources_found_json TEXT NOT NULL DEFAULT '[]',
    relevance_score REAL NOT NULL DEFAULT 0.0,
    match_reasons_json TEXT NOT NULL DEFAULT '[]',
    review_status TEXT NOT NULL DEFAULT 'pending' CHECK (review_status IN ('pending', 'added', 'dismissed')),
    imported_paper_id TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES discovery_runs(id) ON DELETE CASCADE,
    FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_discovery_candidates_run ON discovery_candidates(run_id, review_status);
"""


def ensure_storage_dirs(db_path: Path | None = None, pdf_dir: Path | None = None) -> None:
    """Create local database and PDF storage directories if missing."""
    target_db = db_path or settings.db_path
    target_pdf = pdf_dir or settings.pdf_dir
    target_db.parent.mkdir(parents=True, exist_ok=True)
    target_pdf.mkdir(parents=True, exist_ok=True)


def init_db(db_path: Path | None = None) -> None:
    """Initialize SQLite schema with WAL mode and FTS5 tables."""
    target_db = db_path or settings.db_path
    ensure_storage_dirs(target_db)
    conn = sqlite3.connect(target_db)
    try:
        conn.executescript(SCHEMA_SQL)
        conn.commit()
    finally:
        conn.close()


@contextmanager
def get_db(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    """Yield a SQLite connection configured with row factory and foreign keys."""
    target_db = db_path or settings.db_path
    conn = sqlite3.connect(target_db, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
