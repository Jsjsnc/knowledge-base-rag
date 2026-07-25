from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    app_name: str = "Knowledge Base RAG"
    app_version: str = "0.1.0"
    environment: str = "development"
    debug: bool = False
    api_v1_prefix: str = "/api/v1"
    jwt_secret: SecretStr = SecretStr("change_me_to_a_long_random_value")
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = Field(default=60, ge=5, le=10080)
    allow_legacy_knowledge_base_claim: bool = False
    database_url: str = "postgresql+asyncpg://rag_user:change_me@localhost:5432/knowledge_base_rag"
    redis_url: str = "redis://localhost:16380/0"
    evaluation_results_root: Path = Path("../evaluation-results")
    storage_root: Path = Path("../storage/uploads")
    max_upload_size_mb: int = 20
    web_fetch_timeout_seconds: float = Field(default=15.0, gt=0, le=120)
    max_web_page_size_mb: int = Field(default=5, ge=1, le=20)
    max_web_redirects: int = Field(default=3, ge=0, le=10)
    ingestion_async_enabled: bool = True
    celery_broker_url: str = "redis://localhost:16380/1"
    celery_result_backend: str = "redis://localhost:16380/2"
    ingestion_max_retries: int = Field(default=2, ge=0, le=10)
    ingestion_retry_backoff_seconds: int = Field(default=5, ge=1, le=3600)
    retrieval_cache_enabled: bool = True
    retrieval_cache_ttl_seconds: int = Field(default=300, ge=1, le=86400)
    chunk_size: int = 300
    chunk_overlap: int = 45
    embedding_provider: str = "local_hash"
    embedding_model: str = "local-hash-v1"
    embedding_dimension: int = 1024
    embedding_base_url: str = ""
    embedding_api_key: str = ""
    embedding_timeout_seconds: float = Field(default=60.0, gt=0)
    embedding_batch_size: int = Field(default=10, ge=1, le=100)
    llm_provider: str = "openai_compatible"
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    llm_timeout_seconds: float = Field(default=90.0, gt=0)
    llm_temperature: float = Field(default=0.1, ge=0, le=2)
    llm_input_cost_per_million_tokens: Decimal = Field(
        default=Decimal("0"),
        ge=0,
    )
    llm_output_cost_per_million_tokens: Decimal = Field(
        default=Decimal("0"),
        ge=0,
    )
    llm_cost_currency: str = Field(default="CNY", min_length=1, max_length=10)
    retrieval_mode: Literal[
        "vector",
        "keyword",
        "hybrid",
        "hybrid_rerank",
    ] = "hybrid"
    retrieval_top_k: int = Field(default=5, ge=1, le=50)
    retrieval_candidate_k: int = Field(default=20, ge=1, le=100)
    retrieval_rrf_k: int = Field(default=60, ge=1, le=1000)
    rag_min_relevance_score: float = Field(default=0.35, ge=0, le=1)
    rag_min_keyword_score: float = Field(default=0.01, ge=0)
    rag_min_rerank_score: float = Field(default=0.2, ge=0, le=1)
    rag_context_max_chars: int = Field(default=12000, ge=200)
    rag_history_message_limit: int = Field(default=6, ge=0, le=100)
    rag_query_rewrite_enabled: bool = True
    rag_query_rewrite_max_chars: int = Field(default=1000, ge=20, le=4000)
    rerank_provider: str = "local_overlap"
    rerank_base_url: str = ""
    rerank_api_key: str = ""
    rerank_model: str = "local-overlap-v1"
    rerank_timeout_seconds: float = Field(default=60.0, gt=0)
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    """Return a cached settings instance for the current process."""

    return Settings()
