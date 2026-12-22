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
    embedding_provider: str = Field(default="sentence_transformers", alias="EMBEDDING_PROVIDER")  # sentence_transformers|gemini
    gemini_embedding_model: str = Field(default="gemini-embedding-001", alias="GEMINI_EMBEDDING_MODEL")
    vector_backend: str = Field(default="chroma", alias="VECTOR_BACKEND")  # chroma|weaviate|none
    disable_vector_search: bool = Field(default=False, alias="DISABLE_VECTOR_SEARCH")
    chroma_persist_dir: str = Field(default="./data/chroma", alias="CHROMA_PERSIST_DIR")
    weaviate_url: str = Field(default="", alias="WEAVIATE_URL")
    weaviate_api_key: str = Field(default="", alias="WEAVIATE_API_KEY")
    weaviate_collection: str = Field(default="CustomerSupportChunk", alias="WEAVIATE_COLLECTION")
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

    # LLM (M3) - config-driven, no paid dependency required for mocked/test paths
    llm_primary_provider: str = Field(default="groq", alias="LLM_PRIMARY_PROVIDER")
    llm_fallback_provider: str = Field(default="gemini", alias="LLM_FALLBACK_PROVIDER")
    groq_api_key: str = Field(default="", alias="GROQ_API_KEY")
    groq_model: str = Field(default="openai/gpt-oss-120b", alias="GROQ_MODEL")
    groq_base_url: str = Field(default="https://api.groq.com/openai/v1", alias="GROQ_BASE_URL")
    gemini_api_key: str = Field(default="", alias="GEMINI_API_KEY")
    gemini_model: str = Field(default="gemini-flash-lite-latest", alias="GEMINI_MODEL")
    llm_timeout_seconds: float = Field(default=30.0, alias="LLM_TIMEOUT_SECONDS")
    llm_max_tokens: int = Field(default=700, alias="LLM_MAX_TOKENS")
    llm_temperature: float = Field(default=0.2, alias="LLM_TEMPERATURE")
    chat_history_max_messages: int = Field(default=12, alias="CHAT_HISTORY_MAX_MESSAGES")
    retrieval_min_score: float = Field(default=0.0, alias="RETRIEVAL_MIN_SCORE")  # 0 = no hard gating in M3
    chat_rate_limit_per_minute: int = Field(default=30, alias="CHAT_RATE_LIMIT_PER_MINUTE")

    # Memory (M5-A1 foundations; deterministic, DB-based retrieval, no vector search)
    memory_episodic_ttl_days: int = Field(default=180, alias="MEMORY_EPISODIC_TTL_DAYS")
    memory_semantic_ttl_days: int = Field(default=365, alias="MEMORY_SEMANTIC_TTL_DAYS")
    memory_retrieval_limit: int = Field(default=10, alias="MEMORY_RETRIEVAL_LIMIT")

    # M5-A2 working memory assembly (deterministic, request-time, no retrieval/writes)
    working_memory_max_messages: int = Field(default=20, alias="WORKING_MEMORY_MAX_MESSAGES")
    working_memory_max_tool_results: int = Field(default=5, alias="WORKING_MEMORY_MAX_TOOL_RESULTS")
    working_memory_max_chars_total: int = Field(default=8000, alias="WORKING_MEMORY_MAX_CHARS_TOTAL")
    working_memory_max_chars_per_message: int = Field(default=1200, alias="WORKING_MEMORY_MAX_CHARS_PER_MESSAGE")
    working_memory_max_chars_per_tool_result: int = Field(default=800, alias="WORKING_MEMORY_MAX_CHARS_PER_TOOL_RESULT")
    working_memory_tool_result_stale_seconds: int = Field(default=3600, alias="WORKING_MEMORY_TOOL_RESULT_STALE_SECONDS")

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
