from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (
    ConversionEvent,
    ConversionRun,
    LlmCall,
    Skill,
    SkillInvocation,
    Tool,
    ToolAudit,
    ToolInvocation,
)
from app.serializers import iso, tool_summary
from app.services.usage_buffers import skill_invocation_buffer, tool_call_buffer
from app.worker import get_scheduler_state

router = APIRouter(prefix="/stats", tags=["dashboard"])


@router.get("/overview")
def overview(db: Session = Depends(get_db)) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    since_24h = now - timedelta(hours=24)
    start_day = (now - timedelta(days=13)).date()
    pending_skills = skill_invocation_buffer.pending_by_skill()
    pending_tools = tool_call_buffer.pending_map()

    skill_total = int(db.scalar(select(func.count(Skill.id))) or 0)
    tool_total = int(db.scalar(select(func.count(Tool.id)).where(Tool.status != "disabled")) or 0)
    skill_24h = int(
        db.scalar(select(func.count(SkillInvocation.id)).where(SkillInvocation.created_at >= since_24h))
        or 0
    ) + skill_invocation_buffer.pending_count()
    tool_agg = db.execute(
        select(
            func.coalesce(func.sum(ToolInvocation.count), 0),
            func.coalesce(func.sum(ToolInvocation.error_count), 0),
        ).where(
            ToolInvocation.created_at >= since_24h,
            ToolInvocation.is_aggregate.is_(True),
        )
    ).one()
    pending_tool_24h = sum(
        int(entry["count"])
        for entry in pending_tools.values()
        if entry.get("last_used_at") and entry["last_used_at"] >= since_24h
    )
    tool_24h = int(tool_agg[0]) + pending_tool_24h
    tool_errors_24h = int(tool_agg[1]) + sum(
        int(entry["error_count"])
        for entry in pending_tools.values()
        if entry.get("last_used_at") and entry["last_used_at"] >= since_24h
    )
    token_agg = db.execute(
        select(
            func.coalesce(func.sum(LlmCall.tokens_in), 0),
            func.coalesce(func.sum(LlmCall.tokens_out), 0),
            func.count(LlmCall.id),
        ).where(LlmCall.created_at >= since_24h)
    ).one()
    skill_errors_24h = int(
        db.scalar(
            select(func.count(SkillInvocation.id)).where(
                SkillInvocation.created_at >= since_24h, SkillInvocation.success.is_(False)
            )
        )
        or 0
    )
    total_activity = skill_24h + tool_24h
    total_errors = skill_errors_24h + tool_errors_24h

    # 14-day activity series.
    days = [(start_day + timedelta(days=index)).isoformat() for index in range(14)]
    series = {
        day: {"date": day, "skill_invocations": 0, "tool_calls": 0, "tokens_in": 0, "tokens_out": 0}
        for day in days
    }
    skill_rows = db.execute(
        select(func.date(SkillInvocation.created_at), func.count(SkillInvocation.id))
        .where(SkillInvocation.created_at >= datetime.combine(start_day, datetime.min.time(), tzinfo=timezone.utc))
        .group_by(func.date(SkillInvocation.created_at))
    ).all()
    for day, count in skill_rows:
        key = day.isoformat() if hasattr(day, "isoformat") else str(day)
        if key in series:
            series[key]["skill_invocations"] += int(count)
    tool_rows = db.execute(
        select(func.date(ToolInvocation.created_at), func.sum(ToolInvocation.count))
        .where(
            ToolInvocation.created_at >= datetime.combine(start_day, datetime.min.time(), tzinfo=timezone.utc),
            ToolInvocation.is_aggregate.is_(True),
        )
        .group_by(func.date(ToolInvocation.created_at))
    ).all()
    for day, count in tool_rows:
        key = day.isoformat() if hasattr(day, "isoformat") else str(day)
        if key in series:
            series[key]["tool_calls"] += int(count or 0)
    token_rows = db.execute(
        select(
            func.date(LlmCall.created_at),
            func.sum(LlmCall.tokens_in),
            func.sum(LlmCall.tokens_out),
        )
        .where(LlmCall.created_at >= datetime.combine(start_day, datetime.min.time(), tzinfo=timezone.utc))
        .group_by(func.date(LlmCall.created_at))
    ).all()
    for day, tokens_in, tokens_out in token_rows:
        key = day.isoformat() if hasattr(day, "isoformat") else str(day)
        if key in series:
            series[key]["tokens_in"] += int(tokens_in or 0)
            series[key]["tokens_out"] += int(tokens_out or 0)
    series[days[-1]]["skill_invocations"] += skill_invocation_buffer.pending_count()
    series[days[-1]]["tool_calls"] += tool_call_buffer.pending_count()

    # Conversion states.
    state_rows = db.execute(
        select(Skill.conversion_state, func.count(Skill.id)).group_by(Skill.conversion_state)
    ).all()
    conversion_states = {str(state): int(count) for state, count in state_rows}

    # Top skills by 14-day usage.
    top_skill_rows = db.execute(
        select(
            SkillInvocation.skill_id,
            func.count(SkillInvocation.id),
            func.coalesce(func.sum(SkillInvocation.tokens_in), 0),
            func.coalesce(func.sum(SkillInvocation.tokens_out), 0),
            func.max(SkillInvocation.created_at),
        )
        .where(SkillInvocation.created_at >= datetime.combine(start_day, datetime.min.time(), tzinfo=timezone.utc))
        .group_by(SkillInvocation.skill_id)
    ).all()
    top_usage: dict[int, dict[str, Any]] = {
        int(row[0]): {
            "use_count": int(row[1]),
            "tokens_in": int(row[2]),
            "tokens_out": int(row[3]),
            "last_used_at": row[4],
        }
        for row in top_skill_rows
    }
    for skill_id, pending in pending_skills.items():
        entry = top_usage.setdefault(
            skill_id, {"use_count": 0, "tokens_in": 0, "tokens_out": 0, "last_used_at": pending["last_used_at"]}
        )
        entry["use_count"] += int(pending["count"])
    top_ids = sorted(top_usage, key=lambda sid: top_usage[sid]["use_count"], reverse=True)[:5]
    top_skills = []
    if top_ids:
        skills = {
            skill.id: skill
            for skill in db.scalars(select(Skill).where(Skill.id.in_(top_ids))).all()
        }
        for skill_id in top_ids:
            skill = skills.get(skill_id)
            if skill is None:
                continue
            usage = top_usage[skill_id]
            top_skills.append(
                {
                    "id": skill.id,
                    "name": skill.name,
                    "description": skill.description,
                    "tags": list(skill.tags or []),
                    "conversion_state": skill.conversion_state,
                    "is_scriptable": skill.is_scriptable,
                    "use_count": usage["use_count"],
                    "tokens_in": usage["tokens_in"],
                    "tokens_out": usage["tokens_out"],
                    "last_used_at": iso(usage["last_used_at"]),
                }
            )

    # Top tools by usage.
    tool_perf_rows = db.execute(
        select(
            ToolInvocation.tool_id,
            func.coalesce(func.sum(ToolInvocation.count), 0),
            func.coalesce(func.sum(ToolInvocation.success_count), 0),
            func.coalesce(func.sum(ToolInvocation.total_duration_ms), 0),
        )
        .where(ToolInvocation.is_aggregate.is_(True))
        .group_by(ToolInvocation.tool_id)
    ).all()
    tool_perf = {
        int(tool_id): {
            "calls": int(calls),
            "successes": int(successes),
            "duration_ms": int(duration_ms),
        }
        for tool_id, calls, successes, duration_ms in tool_perf_rows
    }
    tools = db.scalars(select(Tool).where(Tool.status != "disabled")).all()
    for tool in tools:
        pending = pending_tools.get(tool.id, {})
        perf = tool_perf.setdefault(tool.id, {"calls": 0, "successes": 0, "duration_ms": 0})
        perf["calls"] += int(pending.get("count", 0))
        perf["successes"] += int(pending.get("success_count", 0))
        perf["duration_ms"] += int(pending.get("total_duration_ms", 0))
    tools.sort(key=lambda tool: tool_perf.get(tool.id, {}).get("calls", 0), reverse=True)
    top_tools = []
    for tool in tools[:5]:
        perf = tool_perf.get(tool.id, {"calls": 0, "successes": 0, "duration_ms": 0})
        top_tools.append(
            {
                "id": tool.id,
                "name": tool.name,
                "description": tool.description,
                "status": tool.status,
                "use_count": perf["calls"],
                "success_rate": round(perf["successes"] / perf["calls"], 4) if perf["calls"] else None,
                "last_used_at": iso(tool.last_used_at),
                "avg_latency_ms": round(perf["duration_ms"] / perf["calls"], 2)
                if perf["calls"]
                else None,
            }
        )

    # Mixed activity feed.
    activity: list[dict[str, Any]] = []
    recent_skill_rows = db.execute(
        select(SkillInvocation, Skill.name)
        .join(Skill, Skill.id == SkillInvocation.skill_id)
        .order_by(SkillInvocation.created_at.desc())
        .limit(6)
    ).all()
    for invocation, name in recent_skill_rows:
        activity.append(
            {
                "type": "skill_invocation",
                "title": f"{name} ran in {invocation.execution_mode} mode",
                "subtitle": f"{invocation.agent_id or 'unattributed'} · {invocation.tokens_in + invocation.tokens_out} tokens",
                "status": "success" if invocation.success else "error",
                "created_at": iso(invocation.created_at),
                "sort": invocation.created_at,
            }
        )
    recent_tool_rows = db.execute(
        select(ToolInvocation, Tool.name)
        .join(Tool, Tool.id == ToolInvocation.tool_id)
        .where(ToolInvocation.is_aggregate.is_(False))
        .order_by(ToolInvocation.created_at.desc())
        .limit(6)
    ).all()
    for invocation, name in recent_tool_rows:
        activity.append(
            {
                "type": "tool_call",
                "title": f"{name} handled {invocation.count} call{'s' if invocation.count != 1 else ''}",
                "subtitle": f"{invocation.agent_id or 'unattributed'} · {invocation.success_count}/{invocation.count} succeeded",
                "status": "success" if invocation.error_count == 0 else "error",
                "created_at": iso(invocation.created_at),
                "sort": invocation.created_at,
            }
        )
    recent_events = db.execute(
        select(ConversionEvent, Skill.name)
        .join(Skill, Skill.id == ConversionEvent.skill_id)
        .order_by(ConversionEvent.created_at.desc())
        .limit(6)
    ).all()
    for event, name in recent_events:
        activity.append(
            {
                "type": "conversion",
                "title": f"{name}: {event.event.replace('_', ' ')}",
                "subtitle": (event.detail or {}).get("reason", "Pipeline event")[:120],
                "status": "success"
                if event.event in {"published", "generation_verified", "audit_passed", "shadow_completed"}
                else ("error" if "failed" in event.event or "error" in event.event else "info"),
                "created_at": iso(event.created_at),
                "sort": event.created_at,
            }
        )
    recent_audits = db.execute(
        select(ToolAudit, Tool.name)
        .join(Tool, Tool.id == ToolAudit.tool_id)
        .order_by(ToolAudit.created_at.desc())
        .limit(4)
    ).all()
    for audit, name in recent_audits:
        activity.append(
            {
                "type": "audit",
                "title": f"{name} audit {'passed' if audit.success else 'failed'}",
                "subtitle": audit.reason[:120],
                "status": "success" if audit.success else "error",
                "created_at": iso(audit.created_at),
                "sort": audit.created_at,
            }
        )
    activity.sort(key=lambda item: item["sort"], reverse=True)
    for item in activity:
        item.pop("sort", None)
    activity = activity[:14]

    last_run = db.scalar(
        select(ConversionRun).order_by(ConversionRun.started_at.desc(), ConversionRun.id.desc()).limit(1)
    )
    return {
        "kpis": {
            "skills": skill_total,
            "active_tools": tool_total,
            "skill_invocations_24h": skill_24h,
            "tool_calls_24h": tool_24h,
            "tokens_24h": int(token_agg[0]) + int(token_agg[1]),
            "tokens_in_24h": int(token_agg[0]),
            "tokens_out_24h": int(token_agg[1]),
            "llm_calls_24h": int(token_agg[2]),
            "error_rate_24h": round(total_errors / total_activity, 4) if total_activity else 0.0,
        },
        "series": list(series.values()),
        "conversion_states": conversion_states,
        "top_skills": top_skills,
        "top_tools": top_tools,
        "activity": activity,
        "queues": {
            "pending_skill_invocations": skill_invocation_buffer.pending_count(),
            "pending_tool_calls": tool_call_buffer.pending_count(),
            "scheduler": get_scheduler_state(),
            "last_conversion_run": iso(last_run.finished_at or last_run.started_at) if last_run else None,
        },
        "generated_at": now.isoformat(),
    }
