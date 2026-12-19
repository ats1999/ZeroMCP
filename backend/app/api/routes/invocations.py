from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import LlmCall, Skill, SkillInvocation, Tool, ToolInvocation
from app.serializers import iso, llm_call_dict
from app.services.usage_buffers import tool_call_buffer

router = APIRouter(tags=["invocations"])


@router.get("/invocations/skills")
def skill_invocations(
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    skill_id: int | None = Query(default=None),
    agent_id: str | None = Query(default=None),
    mode: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    stmt = select(SkillInvocation, Skill.name).join(Skill, Skill.id == SkillInvocation.skill_id)
    count_stmt = select(func.count(SkillInvocation.id))
    if skill_id is not None:
        stmt = stmt.where(SkillInvocation.skill_id == skill_id)
        count_stmt = count_stmt.where(SkillInvocation.skill_id == skill_id)
    if agent_id:
        stmt = stmt.where(SkillInvocation.agent_id == agent_id)
        count_stmt = count_stmt.where(SkillInvocation.agent_id == agent_id)
    if mode:
        stmt = stmt.where(SkillInvocation.execution_mode == mode)
        count_stmt = count_stmt.where(SkillInvocation.execution_mode == mode)
    total = int(db.scalar(count_stmt) or 0)
    rows = db.execute(
        stmt.order_by(SkillInvocation.created_at.desc(), SkillInvocation.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "items": [
            {
                "id": row.SkillInvocation.id,
                "skill_id": row.SkillInvocation.skill_id,
                "skill_name": row.name,
                "agent_id": row.SkillInvocation.agent_id,
                "execution_mode": row.SkillInvocation.execution_mode,
                "success": row.SkillInvocation.success,
                "tokens_in": row.SkillInvocation.tokens_in,
                "tokens_out": row.SkillInvocation.tokens_out,
                "latency_ms": row.SkillInvocation.latency_ms,
                "error": row.SkillInvocation.error,
                "created_at": iso(row.SkillInvocation.created_at),
            }
            for row in rows
        ],
    }


@router.get("/invocations/tools")
def tool_invocations(
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    tool_id: int | None = Query(default=None),
    agent_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    stmt = (
        select(ToolInvocation, Tool.name)
        .join(Tool, Tool.id == ToolInvocation.tool_id)
        .where(ToolInvocation.is_aggregate.is_(False))
    )
    count_stmt = select(func.count(ToolInvocation.id)).where(ToolInvocation.is_aggregate.is_(False))
    if tool_id is not None:
        stmt = stmt.where(ToolInvocation.tool_id == tool_id)
        count_stmt = count_stmt.where(ToolInvocation.tool_id == tool_id)
    if agent_id:
        stmt = stmt.where(ToolInvocation.agent_id == agent_id)
        count_stmt = count_stmt.where(ToolInvocation.agent_id == agent_id)
    total = int(db.scalar(count_stmt) or 0)
    rows = db.execute(
        stmt.order_by(ToolInvocation.created_at.desc(), ToolInvocation.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "pending_total": tool_call_buffer.pending_count(),
        "items": [
            {
                "id": row.ToolInvocation.id,
                "tool_id": row.ToolInvocation.tool_id,
                "tool_name": row.name,
                "agent_id": row.ToolInvocation.agent_id,
                "count": row.ToolInvocation.count,
                "success_count": row.ToolInvocation.success_count,
                "error_count": row.ToolInvocation.error_count,
                "total_duration_ms": row.ToolInvocation.total_duration_ms,
                "created_at": iso(row.ToolInvocation.created_at),
            }
            for row in rows
        ],
    }


@router.get("/llm-calls")
def llm_calls(
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    purpose: str | None = Query(default=None),
    skill_id: int | None = Query(default=None),
    tool_id: int | None = Query(default=None),
    success: bool | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    stmt = select(LlmCall)
    count_stmt = select(func.count(LlmCall.id))
    if purpose:
        stmt = stmt.where(LlmCall.purpose == purpose)
        count_stmt = count_stmt.where(LlmCall.purpose == purpose)
    if skill_id is not None:
        stmt = stmt.where(LlmCall.skill_id == skill_id)
        count_stmt = count_stmt.where(LlmCall.skill_id == skill_id)
    if tool_id is not None:
        stmt = stmt.where(LlmCall.tool_id == tool_id)
        count_stmt = count_stmt.where(LlmCall.tool_id == tool_id)
    if success is not None:
        stmt = stmt.where(LlmCall.success.is_(success))
        count_stmt = count_stmt.where(LlmCall.success.is_(success))
    total = int(db.scalar(count_stmt) or 0)
    rows = db.scalars(
        stmt.order_by(LlmCall.created_at.desc(), LlmCall.id.desc()).limit(limit).offset(offset)
    ).all()
    return {"total": total, "limit": limit, "offset": offset, "items": [llm_call_dict(row) for row in rows]}


@router.get("/agents")
def agents(db: Session = Depends(get_db)) -> dict[str, Any]:
    skill_rows = db.execute(
        select(
            SkillInvocation.agent_id,
            func.count(SkillInvocation.id),
            func.coalesce(func.sum(SkillInvocation.tokens_in), 0),
            func.coalesce(func.sum(SkillInvocation.tokens_out), 0),
            func.max(SkillInvocation.created_at),
        ).group_by(SkillInvocation.agent_id)
    ).all()
    tool_rows = db.execute(
        select(
            ToolInvocation.agent_id,
            func.coalesce(func.sum(ToolInvocation.count), 0),
            func.max(ToolInvocation.created_at),
        )
        .where(ToolInvocation.is_aggregate.is_(False))
        .group_by(ToolInvocation.agent_id)
    ).all()
    result: dict[str, dict[str, Any]] = {}
    for agent_id, count, tokens_in, tokens_out, last_used in skill_rows:
        key = agent_id or "unattributed"
        entry = result.setdefault(
            key,
            {
                "agent_id": key,
                "skill_invocations": 0,
                "tool_calls": 0,
                "tokens_in": 0,
                "tokens_out": 0,
                "last_used_at": None,
            },
        )
        entry["skill_invocations"] += int(count)
        entry["tokens_in"] += int(tokens_in)
        entry["tokens_out"] += int(tokens_out)
        if last_used and (entry["last_used_at"] is None or last_used > entry["last_used_at"]):
            entry["last_used_at"] = last_used
    for agent_id, count, last_used in tool_rows:
        key = agent_id or "unattributed"
        entry = result.setdefault(
            key,
            {
                "agent_id": key,
                "skill_invocations": 0,
                "tool_calls": 0,
                "tokens_in": 0,
                "tokens_out": 0,
                "last_used_at": None,
            },
        )
        entry["tool_calls"] += int(count)
        if last_used and (entry["last_used_at"] is None or last_used > entry["last_used_at"]):
            entry["last_used_at"] = last_used
    items = sorted(result.values(), key=lambda item: item["skill_invocations"] + item["tool_calls"], reverse=True)
    for item in items:
        item["last_used_at"] = iso(item["last_used_at"])
    return {"items": items}
