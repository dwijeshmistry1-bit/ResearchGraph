from pathlib import Path
from pydantic_settings import BaseSettings


BASE_DIR = Path(__file__).resolve().parents[2]
ROOT_DIR = BASE_DIR.parent


class Settings(BaseSettings):
    """Application configuration for the local RESEARCHGRAPH workspace."""

    app_name: str = "RESEARCHGRAPH API"
    api_prefix: str = "/api"
    data_dir: Path = ROOT_DIR / "data"
    db_path: Path = ROOT_DIR / "data" / "researchgraph.db"
    pdf_dir: Path = ROOT_DIR / "data" / "pdfs"
    max_upload_bytes: int = 50 * 1024 * 1024  # 50 MB ceiling for local PDFs
    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]
    # Optional free academic API enhancements (configured via env vars, never hardcoded)
    openalex_email: str | None = None
    s2_api_key: str | None = None
    discovery_timeout_seconds: float = 12.0
    discovery_cache_ttl_hours: int = 24
    # Optional BYOK LLM analysis (disabled unless configured via env vars)
    llm_provider: str | None = None
    llm_api_key: str | None = None
    llm_model: str | None = None
    llm_base_url: str | None = None
    llm_timeout_seconds: float = 20.0
    analysis_cache_ttl_hours: int = 168

    model_config = {"env_prefix": "RESEARCHGRAPH_"}


settings = Settings()
