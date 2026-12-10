# RESEARCHGRAPH (Milestones 1, 2 & 3)

Lightweight, canvas-first AI research workspace designed for local execution on 8 GB RAM hardware.

## Implemented Features
- **Milestone 1 — Visual Canvas & PDF Upload**: FastAPI + SQLite (WAL mode + FTS5) + PyMuPDF coordinate-aware PDF parser + React Flow interactive canvas (`question`, `paper`, `concept`, `note`, `insight`, `cluster` nodes, evidence-backed typed connections, node/edge inspector, and drag-and-drop optional PDF import).
- **Milestone 2 — Autonomous Research Discovery**: Multi-source search across **OpenAlex**, **Semantic Scholar**, and **arXiv** with SQLite response caching, cross-source deduplication, transparent relevance scoring, graceful partial-failure/rate-limit handling, and a researcher review drawer to inspect abstracts, dismiss irrelevant hits, and selectively add papers (with optional open-access PDF retrieval) onto the canvas.
- **Milestone 3 — Structured Paper Analysis**: Manual, on-demand **Analyze Paper** extraction of methodology, datasets, metrics, findings, and limitations using a zero-key local heuristic extractor by default (clearly labeled for researcher verification), with clickable page/chunk source citations and SQLite result caching.

## Optional Environment Variables (No Hardcoded Keys)
All core features work with zero API keys. Optional environment variables:
- `RESEARCHGRAPH_OPENALEX_EMAIL` — Contact email sent in OpenAlex `mailto` polite-pool queries.
- `RESEARCHGRAPH_S2_API_KEY` — Optional Semantic Scholar API key.
- `RESEARCHGRAPH_LLM_PROVIDER` — Optional BYOK LLM provider (`gemini` or `openai_compatible`), disabled by default.
- `RESEARCHGRAPH_LLM_API_KEY` — Optional BYOK LLM API key (never exposed in UI or logs).
- `RESEARCHGRAPH_LLM_MODEL` — Optional model name override.
- `RESEARCHGRAPH_LLM_BASE_URL` — Optional OpenAI-compatible base URL override.

## Running Locally (Windows PowerShell)

### 1. Backend
```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

### 2. Frontend
```powershell
cd frontend
npm.cmd run dev
```

Then open `http://localhost:5173`.
