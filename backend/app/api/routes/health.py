from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.services.embeddings import get_embedding_service
from app.services.llm_service import is_llm_configured
from app.services.usage_buffers import skill_invocation_buffer, tool_call_buffer
from app.storage import get_storage
from app.worker import get_scheduler_state

router = APIRouter(tags=["health"])


@router.get("/health")
def health(db: Session = Depends(get_db)) -> dict[str, Any]:
    database_ok = True
    extensions: dict[str, str] = {}
    error: str | None = None
    try:
        db.execute(text("SELECT 1"))
        rows = db.execute(
            text("SELECT extname, extversion FROM pg_extension WHERE extname IN ('vector', 'pg_search')")
        ).all()
        extensions = {str(row[0]): str(row[1]) for row in rows}
    except Exception as exc:
        database_ok = False
        error = str(exc)[:300]
    embedding = get_embedding_service()
    return {
        "status": "ok" if database_ok and {"vector", "pg_search"} <= set(extensions) else "degraded",
        "app": settings.app_name,
        "version": settings.app_version,
        "time": datetime.now(timezone.utc).isoformat(),
        "database": {"ok": database_ok, "extensions": extensions, "error": error},
        "llm": {"configured": is_llm_configured(), "model": settings.llm_model},
        "embeddings": {
            "provider": embedding.provider,
            "model": embedding.model,
            "dimension": embedding.dim,
        },
        "storage": {"backend": get_storage().backend_name},
        "buffers": {
            "pending_skill_invocations": skill_invocation_buffer.pending_count(),
            "pending_tool_calls": tool_call_buffer.pending_count(),
        },
        "scheduler": get_scheduler_state(),
        "workers_enabled": settings.background_workers,
    }
