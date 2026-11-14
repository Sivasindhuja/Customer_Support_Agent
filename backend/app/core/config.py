from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = Field(default="development", alias="APP_ENV")
    app_name: str = Field(default="ai-ecommerce-support-agent", alias="APP_NAME")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    base_url: str = Field(default="http://localhost:8000", alias="BASE_URL")
    frontend_origin: str = Field(default="http://localhost:5173", alias="FRONTEND_ORIGIN")

    database_url: str = Field(default="sqlite:///./data/app.db", alias="DATABASE_URL")

    session_secret: str = Field(default="change-me-in-env", alias="SESSION_SECRET")
    session_cookie_name: str = Field(default="support_session", alias="SESSION_COOKIE_NAME")
    session_cookie_secure: bool = Field(default=False, alias="SESSION_COOKIE_SECURE")
    session_cookie_samesite: str = Field(default="lax", alias="SESSION_COOKIE_SAMESITE")
    session_max_age_seconds: int = Field(default=86400, alias="SESSION_MAX_AGE_SECONDS")
    csrf_cookie_name: str = Field(default="csrf_token", alias="CSRF_COOKIE_NAME")

    cors_allow_origins: str = Field(
        default="http://localhost:5173", alias="CORS_ALLOW_ORIGINS"
    )

    # Retrieval / knowledge (M2)
    embedding_model: str = Field(default="sentence-transformers/all-MiniLM-L6-v2", alias="EMBEDDING_MODEL")
    chroma_persist_dir: str = Field(default="./data/chroma", alias="CHROMA_PERSIST_DIR")
    bm25_index_path: str = Field(default="./data/bm25/index.pkl", alias="BM25_INDEX_PATH")
    reranker_enabled: bool = Field(default=False, alias="RERANKER_ENABLED")
    retrieval_top_k: int = Field(default=5, alias="RETRIEVAL_TOP_K")
    semantic_top_k: int = Field(default=10, alias="SEMANTIC_TOP_K")
    bm25_top_k: int = Field(default=10, alias="BM25_TOP_K")
    rrf_k: int = Field(default=60, alias="RRF_K")
    chunk_size: int = Field(default=500, alias="CHUNK_SIZE")
    chunk_overlap: int = Field(default=50, alias="CHUNK_OVERLAP")
    embedding_batch_size: int = Field(default=16, alias="EMBEDDING_BATCH_SIZE")
    max_upload_size_bytes: int = Field(default=5 * 1024 * 1024, alias="MAX_UPLOAD_SIZE_BYTES")  # 5MB default
    allowed_upload_types: str = Field(default="text/plain,text/markdown,application/pdf", alias="ALLOWED_UPLOAD_TYPES")

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.cors_allow_origins.split(",") if o.strip()]

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def project_root(self) -> Path:
        # backend/app/core/config.py -> backend/app/core -> backend/app -> backend -> root
        return Path(__file__).resolve().parents[3]

    @property
    def allowed_upload_types_list(self) -> List[str]:
        return [t.strip().lower() for t in self.allowed_upload_types.split(",") if t.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
