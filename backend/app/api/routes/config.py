from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.schemas import ConfigUpdateRequest
from app.config import settings
from app.database import get_db
from app.services import config_service
from app.services.embeddings import get_embedding_service
from app.services.llm_service import is_llm_configured
from app.storage import get_storage

router = APIRouter(prefix="/config", tags=["configuration"])


@router.get("")
def get_config(db: Session = Depends(get_db)) -> dict[str, Any]:
    return {"items": config_service.list_config(db)}


@router.put("")
def update_config(payload: ConfigUpdateRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        values = config_service.update_values(db, payload.values)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"message": "Configuration updated", "values": values}


@router.get("/runtime")
def runtime() -> dict[str, Any]:
    embedding = get_embedding_service()
    return {
        "app_name": settings.app_name,
        "version": settings.app_version,
        "database_url": settings.database_url.split("@")[-1] if "@" in settings.database_url else "configured",
        "llm": {
            "configured": is_llm_configured(),
            "base_url": settings.llm_base_url,
            "model": settings.llm_model,
            "timeout_seconds": settings.llm_timeout_seconds,
        },
        "embeddings": {
            "provider": embedding.provider,
            "model": embedding.model,
            "dimension": embedding.dim,
            "local": embedding.is_local,
        },
        "storage": {
            "backend": get_storage().backend_name,
            "s3_bucket": settings.s3_bucket or None,
            "s3_prefix": settings.s3_prefix if settings.s3_bucket else None,
        },
        "workers_enabled": settings.background_workers,
        "seeded_demo_data": settings.seed_demo_data,
    }
