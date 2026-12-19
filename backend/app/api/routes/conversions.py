from __future__ import annotations

from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import ConversionRun, Skill
from app.serializers import run_dict
from app.services import conversion_service
from app.worker import get_scheduler_state

router = APIRouter(prefix="/conversions", tags=["conversions"])


@router.get("/status")
def status(db: Session = Depends(get_db)) -> dict[str, Any]:
    data = conversion_service.conversion_status(db)
    data["scheduler"] = get_scheduler_state()
    return data


@router.get("/runs")
def runs(limit: int = Query(default=20, ge=1, le=100), db: Session = Depends(get_db)) -> dict[str, Any]:
    rows = db.scalars(
        select(ConversionRun).order_by(ConversionRun.started_at.desc(), ConversionRun.id.desc()).limit(limit)
    ).all()
    return {"items": [run_dict(row) for row in rows]}


@router.post("/run")
def trigger(
    background_tasks: BackgroundTasks,
    skill_id: int | None = Query(default=None),
    background: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if skill_id is not None and db.get(Skill, skill_id) is None:
        raise HTTPException(status_code=404, detail=f"Skill {skill_id} was not found")
    if conversion_service.is_cycle_running():
        raise HTTPException(status_code=409, detail="A conversion cycle is already running")
    if background:
        background_tasks.add_task(conversion_service.run_cycle, "manual", skill_id)
        return {"status": "started", "skill_id": skill_id, "background": True}
    return conversion_service.run_cycle(trigger="manual", skill_id=skill_id)
