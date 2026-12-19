"""Bootstrap configuration.

Only secrets and infrastructure settings come from environment variables.
Operational (non-secret) configuration lives in the ``app_config`` table and is
read through :mod:`app.services.config_service`.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    try:
        return int(raw) if raw not in (None, "") else default
    except ValueError:
        return default


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    app_name: str = "ZeroMCP"
    app_version: str = "0.1.0"
    database_url: str = "postgresql+psycopg://zeromcp:zeromcp@localhost:5433/zeromcp"

    # LLM
    llm_api_key: str = ""
    llm_base_url: str = "https://api.openai.com/v1"
    llm_model: str = "gpt-4o-mini"
    llm_timeout_seconds: int = 90

    # Embeddings
    embedding_provider: str = "hash"  # hash | openai
    embedding_model: str = "text-embedding-3-small"
    embedding_dimension: int = 384
    embedding_api_key: str = ""
    embedding_base_url: str = ""

    # Object storage
    s3_bucket: str = ""
    s3_prefix: str = "zeromcp/"
    s3_region: str = "us-east-1"
    s3_endpoint_url: str = ""
    s3_access_key_id: str = ""
    s3_secret_access_key: str = ""

    # Runtime
    seed_demo_data: bool = False
    background_workers: bool = True
    cors_origins: str = "*"
    log_level: str = "INFO"
    static_dir: str = ""


def _load() -> Settings:
    embedding_provider = os.getenv("EMBEDDING_PROVIDER", "hash").strip().lower()
    dimension = _env_int("EMBEDDING_DIMENSION", 384)
    if embedding_provider == "openai" and "EMBEDDING_DIMENSION" not in os.environ:
        dimension = 1536
    return Settings(
        database_url=os.getenv(
            "DATABASE_URL",
            "postgresql+psycopg://zeromcp:zeromcp@localhost:5433/zeromcp",
        ),
        llm_api_key=os.getenv("LLM_API_KEY", ""),
        llm_base_url=os.getenv("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/"),
        llm_model=os.getenv("LLM_MODEL", "gpt-4o-mini"),
        llm_timeout_seconds=_env_int("LLM_TIMEOUT_SECONDS", 90),
        embedding_provider=embedding_provider,
        embedding_model=os.getenv("EMBEDDING_MODEL", "text-embedding-3-small"),
        embedding_dimension=dimension,
        embedding_api_key=os.getenv("EMBEDDING_API_KEY", ""),
        embedding_base_url=os.getenv("EMBEDDING_BASE_URL", "").rstrip("/"),
        s3_bucket=os.getenv("S3_BUCKET", ""),
        s3_prefix=os.getenv("S3_PREFIX", "zeromcp/"),
        s3_region=os.getenv("S3_REGION", "us-east-1"),
        s3_endpoint_url=os.getenv("S3_ENDPOINT_URL", ""),
        s3_access_key_id=os.getenv("S3_ACCESS_KEY_ID", ""),
        s3_secret_access_key=os.getenv("S3_SECRET_ACCESS_KEY", ""),
        seed_demo_data=_env_bool("SEED_DEMO_DATA", False),
        background_workers=_env_bool("BACKGROUND_WORKERS", True),
        cors_origins=os.getenv("CORS_ORIGINS", "*"),
        log_level=os.getenv("LOG_LEVEL", "INFO"),
        static_dir=os.getenv("STATIC_DIR", ""),
    )


@lru_cache
def get_settings() -> Settings:
    return _load()


settings = get_settings()
