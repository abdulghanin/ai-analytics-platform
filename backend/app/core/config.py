"""
Core application configuration using Pydantic Settings.
Loads from environment variables / .env file.
"""
from functools import lru_cache
from typing import List

from pydantic import AnyHttpUrl, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ─── App ───────────────────────────────────────────────────
    APP_NAME: str = "AI Analytics Platform"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = False
    ENVIRONMENT: str = "production"

    @field_validator("DEBUG", mode="before")
    @classmethod
    def parse_debug_flag(cls, value):
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in {"release", "prod", "production", "false", "0", "no", "off"}:
                return False
            if normalized in {"debug", "dev", "development", "true", "1", "yes", "on"}:
                return True
        return value

    # ─── Database ──────────────────────────────────────────────
    DATABASE_URL: str = "postgresql+asyncpg://analytics:analytics_secret@localhost:5432/analytics_db"
    DATABASE_POOL_SIZE: int = 20
    DATABASE_MAX_OVERFLOW: int = 40
    DATABASE_POOL_TIMEOUT: int = 30
    DATABASE_STATEMENT_TIMEOUT_MS: int = 60000

    # ─── Redis ─────────────────────────────────────────────────
    REDIS_URL: str = "redis://:redis_secret@localhost:6379/0"
    REDIS_CACHE_TTL: int = 3600  # 1 hour
    REDIS_DOCUMENT_QUEUE_KEY: str = "documents:processing"
    DOCUMENT_PROCESSING_LOCK_TTL: int = 3600

    # ─── Qdrant ────────────────────────────────────────────────
    QDRANT_HOST: str = "localhost"
    QDRANT_PORT: int = 6333
    QDRANT_HTTPS: bool = False
    QDRANT_API_KEY: str = "qdrant_secret"
    QDRANT_COLLECTION: str = "analytics_docs"
    QDRANT_VECTOR_SIZE: int = 1024  # BGE-M3 output size

    # ─── JWT ───────────────────────────────────────────────────
    JWT_SECRET_KEY: str = "super_secret_jwt_key_minimum_32_chars"
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    JWT_REFRESH_TOKEN_EXPIRE_DAYS: int = 30

    # ─── CORS ──────────────────────────────────────────────────
    CORS_ORIGINS: str = "http://localhost:3000"

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",")]

    # ─── OpenAI ────────────────────────────────────────────────
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o-mini"
    OPENAI_MAX_TOKENS: int = 1600
    OPENAI_TIMEOUT: int = 120
    OPENAI_BASE_URL: str = "https://api.openai.com/v1"

    # ─── Embeddings ────────────────────────────────────────────
    EMBEDDING_MODEL: str = "BAAI/bge-m3"
    EMBEDDING_BATCH_SIZE: int = 32
    EMBEDDING_DEVICE: str = "cpu"  # or "cuda"
    EMBEDDING_CONCURRENCY: int = 1

    # ─── File Upload ───────────────────────────────────────────
    UPLOAD_DIR: str = "/app/uploads"
    MAX_UPLOAD_SIZE_MB: int = 100
    ALLOWED_EXTENSIONS: List[str] = ["pdf", "xlsx", "xls", "csv", "docx"]
    PDF_EXTRACT_TABLES: bool = False
    PDF_MAX_TABLE_PAGES: int = 5
    DOCUMENT_PROCESSING_CONCURRENCY: int = 2
    WARM_UP_EMBEDDINGS_ON_STARTUP: bool = False

    # ─── RAG ───────────────────────────────────────────────────
    RAG_CHUNK_SIZE: int = 512
    RAG_CHUNK_OVERLAP: int = 64
    RAG_TOP_K: int = 6
    RAG_SCORE_THRESHOLD: float = 0.25
    RAG_MAX_CONTEXT_TOKENS: int = 4000
    RAG_MAX_HISTORY_MESSAGES: int = 8
    TABULAR_RAG_MAX_ROWS: int = 2000
    EXCEL_SUMMARY_ROW_THRESHOLD: int = 5000
    EXCEL_SAMPLE_ROW_LIMIT: int = 5000
    MAX_STORED_ROWS_PER_SHEET: int = 50000
    SCHEMA_INFERENCE_MAX_ROWS: int = 2000
    DB_INSERT_BATCH_SIZE: int = 2000
    QDRANT_UPSERT_BATCH_SIZE: int = 256
    QDRANT_WAIT_FOR_UPSERT: bool = False
    QUERY_EMBEDDING_CACHE_TTL: int = 3600
    ANALYTICS_CACHE_TTL: int = 300

    # ─── Analytics ─────────────────────────────────────────────
    FORECAST_PERIODS: int = 12
    ANOMALY_CONTAMINATION: float = 0.05

    @property
    def max_upload_bytes(self) -> int:
        return self.MAX_UPLOAD_SIZE_MB * 1024 * 1024


@lru_cache()
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
