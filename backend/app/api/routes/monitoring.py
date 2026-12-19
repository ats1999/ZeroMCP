from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.utils import skill_usage_map
from app.database import get_db
from app.models import ConversionEvent, Skill, Tool, ToolAudit, ToolInvocation
from app.serializers import audit_dict, event_dict, iso
from app.services import config_service
from app.services.usage_buffers import skill_invocation_buffer, tool_call_buffer
from app.worker import get_scheduler_state

router = APIRouter(prefix="/monitoring", tags=["monitoring"])


@router.get("/queues")
def queues(db: Session = Depends(get_db)) -> dict[str, Any]:
    cfg = config_service.get_all(db)
    return {
        "skill_invocations": {
            "pending": skill_invocation_buffer.pending_count(),
            "last_flush_at": iso(skill_invocation_buffer.last_flush_at),
            "flushed_total": skill_invocation_buffer.flushed_total,
            "flush_interval_seconds": int(cfg["metrics.skill_flush_seconds"]),
        },
        "tool_calls": {
            "pending": tool_call_buffer.pending_count(),
            "pending_errors": tool_call_buffer.pending_total_errors(),
            "last_flush_at": iso(tool_call_buffer.last_flush_at),
            "flushed_total": tool_call_buffer.flushed_total,
            "flush_interval_seconds": int(cfg["metrics.tool_flush_seconds"]),
            "by_tool": {
                str(tool_id): {
                    "count": entry["count"],
                    "last_used_at": iso(entry["last_used_at"]),
                }
                for tool_id, entry in tool_call_buffer.pending_map().items()
            },
        },
        "scheduler": get_scheduler_state(),
        "now": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/tool-audits")
def tool_audits(
    limit: int = Query(default=50, ge=1, le=200),
    success: bool | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    stmt = select(ToolAudit, Tool.name).join(Tool, Tool.id == ToolAudit.tool_id)
    count_stmt = select(func.count(ToolAudit.id))
    if success is not None:
        stmt = stmt.where(ToolAudit.success.is_(success))
        count_stmt = count_stmt.where(ToolAudit.success.is_(success))
    total = int(db.scalar(count_stmt) or 0)
    rows = db.execute(stmt.order_by(ToolAudit.created_at.desc()).limit(limit)).all()
    items = []
    for audit, name in rows:
        item = audit_dict(audit)
        item["tool_name"] = name
        items.append(item)
    return {"total": total, "items": items}


@router.get("/events")
def conversion_events(
    limit: int = Query(default=100, ge=1, le=500),
    skill_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    stmt = select(ConversionEvent, Skill.name).join(Skill, Skill.id == ConversionEvent.skill_id)
    count_stmt = select(func.count(ConversionEvent.id))
    if skill_id is not None:
        stmt = stmt.where(ConversionEvent.skill_id == skill_id)
        count_stmt = count_stmt.where(ConversionEvent.skill_id == skill_id)
    total = int(db.scalar(count_stmt) or 0)
    rows = db.execute(stmt.order_by(ConversionEvent.created_at.desc()).limit(limit)).all()
    items = []
    for event, name in rows:
        item = event_dict(event)
        item["skill_name"] = name
        items.append(item)
    return {"total": total, "items": items}


@router.get("/summary")
def summary(db: Session = Depends(get_db)) -> dict[str, Any]:
    tool_count = int(db.scalar(select(func.count(Tool.id))) or 0)
    active_tools = int(
        db.scalar(select(func.count(Tool.id)).where(Tool.status == "active")) or 0
    )
    degraded_tools = int(
        db.scalar(select(func.count(Tool.id)).where(Tool.status == "degraded")) or 0
    )
    audit_total = int(db.scalar(select(func.count(ToolAudit.id))) or 0)
    audit_passed = int(
        db.scalar(select(func.count(ToolAudit.id)).where(ToolAudit.success.is_(True))) or 0
    )
    tool_call_agg = db.execute(
        select(
            func.coalesce(func.sum(ToolInvocation.count), 0),
            func.coalesce(func.sum(ToolInvocation.error_count), 0),
        ).where(ToolInvocation.is_aggregate.is_(True))
    ).one()
    return {
        "tools": {
            "total": tool_count,
            "active": active_tools,
            "degraded": degraded_tools,
            "disabled": tool_count - active_tools - degraded_tools,
        },
        "tool_calls": {
            "flushed": int(tool_call_agg[0]),
            "errors": int(tool_call_agg[1]),
            "pending": tool_call_buffer.pending_count(),
        },
        "audits": {
            "total": audit_total,
            "passed": audit_passed,
            "failed": audit_total - audit_passed,
            "pass_rate": round(audit_passed / audit_total, 4) if audit_total else None,
        },
        "skills": len(skill_usage_map(db)),
        "queues": {
            "pending_skill_invocations": skill_invocation_buffer.pending_count(),
            "pending_tool_calls": tool_call_buffer.pending_count(),
        },
        "scheduler": get_scheduler_state(),
    }
