from __future__ import annotations

import logging
import time

from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.database import Base, SessionLocal, engine
from app.models import EMBEDDING_DIM  # noqa: F401 - imported so create_all sees all models
from app.services import config_service

logger = logging.getLogger(__name__)


def wait_for_database(max_attempts: int = 30) -> None:
    last_error: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
            return
        except OperationalError as exc:
            last_error = exc
            logger.info("Waiting for PostgreSQL (%s/%s)", attempt, max_attempts)
            time.sleep(2)
    raise RuntimeError("PostgreSQL did not become available") from last_error


def init_db() -> None:
    wait_for_database()
    with engine.begin() as connection:
        connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        connection.execute(text("CREATE EXTENSION IF NOT EXISTS pg_search"))
    Base.metadata.create_all(engine)
    with engine.begin() as connection:
        # Lightweight forward migration for installs created before aggregate rows were explicit.
        connection.execute(
            text(
                "ALTER TABLE tool_invocations ADD COLUMN IF NOT EXISTS "
                "is_aggregate boolean NOT NULL DEFAULT false"
            )
        )
        connection.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_tool_invocations_is_aggregate "
                "ON tool_invocations (is_aggregate)"
            )
        )
        # pg_search BM25 indexes (ParadeDB uses the current access method name).
        connection.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_skill_chunks_bm25 "
                "ON skill_chunks USING paradedb (id, content)"
            )
        )
        connection.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_tool_chunks_bm25 "
                "ON tool_chunks USING paradedb (id, content)"
            )
        )
        # pgvector HNSW indexes for cosine similarity.
        connection.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_skill_chunks_embedding_hnsw "
                "ON skill_chunks USING hnsw (embedding vector_cosine_ops)"
            )
        )
        connection.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_tool_chunks_embedding_hnsw "
                "ON tool_chunks USING hnsw (embedding vector_cosine_ops)"
            )
        )
    with SessionLocal() as db:
        config_service.ensure_defaults(db)
    logger.info("Database ready (embedding dimension=%s)", EMBEDDING_DIM)
