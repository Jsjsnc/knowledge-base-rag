from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    app_name: str = "Knowledge Base RAG"
    app_version: str = "0.1.0"
    environment: str = "development"
    debug: bool = False
    api_v1_prefix: str = "/api/v1"
    database_url: str = (
        "postgresql+asyncpg://rag_user:change_me@localhost:5432/"
        "knowledge_base_rag"
    )
    redis_url: str = "redis://localhost:6380/0"
    storage_root: Path = Path("../storage/uploads")
    max_upload_size_mb: int = 20
    chunk_size: int = 800
    chunk_overlap: int = 120
    embedding_provider: str = "local_hash"
    embedding_model: str = "local-hash-v1"
    embedding_dimension: int = 1024
    embedding_base_url: str = ""
    embedding_api_key: str = ""
    embedding_timeout_seconds: float = 60.0
    retrieval_top_k: int = 5
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    """Return a cached settings instance for the current process."""

    return Settings()
