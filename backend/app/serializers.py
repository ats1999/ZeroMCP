from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.models import ConversionEvent, ConversionRun, LlmCall, Skill, Tool, ToolAudit


def iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


def skill_summary(
    skill: Skill,
    *,
    use_count: int | None = None,
    last_used_at: datetime | None = None,
) -> dict[str, Any]:
    return {
        "id": skill.id,
        "name": skill.name,
        "slug": skill.slug,
        "description": skill.description,
        "tags": list(skill.tags or []),
        "version": skill.version,
        "hash": skill.hash,
        "is_scriptable": skill.is_scriptable,
        "author": skill.author,
        "conversion_state": skill.conversion_state,
        "conversion_reason": skill.conversion_reason,
        "conversion_error": skill.conversion_error,
        "last_checked_at": iso(skill.last_checked_at),
        "shadow_successes": skill.shadow_successes,
        "shadow_target": skill.shadow_target,
        "published_tool_id": skill.published_tool_id,
        "script_version": skill.script_version,
        "has_script": bool(skill.script_key),
        "created_at": iso(skill.created_at),
        "updated_at": iso(skill.updated_at),
        "use_count": use_count,
        "last_used_at": iso(last_used_at),
    }


def skill_detail(skill: Skill, *, use_count: int | None = None, last_used_at: datetime | None = None) -> dict[str, Any]:
    data = skill_summary(skill, use_count=use_count, last_used_at=last_used_at)
    data.update(
        {
            "content": skill.content,
            "skill_md": skill.skill_md,
            "file_manifest": skill.file_manifest or [],
            "input_schema": skill.input_schema,
            "output_schema": skill.output_schema,
            "conversion_stats": skill.conversion_stats,
            "last_conversion_attempt_at": iso(skill.last_conversion_attempt_at),
            "bundle_url": f"/api/v1/skills/{skill.id}/bundle",
            "script_url": f"/api/v1/skills/{skill.id}/script" if skill.script_key else None,
        }
    )
    return data


def tool_summary(tool: Tool, pending: dict[str, Any] | None = None) -> dict[str, Any]:
    pending = pending or {}
    pending_count = int(pending.get("count", 0))
    pending_last = pending.get("last_used_at")
    last_used = tool.last_used_at
    if pending_last is not None and (last_used is None or pending_last > last_used):
        last_used = pending_last
    return {
        "id": tool.id,
        "skill_id": tool.skill_id,
        "source_skill_name": tool.source_skill_name,
        "name": tool.name,
        "slug": tool.slug,
        "description": tool.description,
        "tags": list(tool.tags or []),
        "version": tool.version,
        "status": tool.status,
        "input_schema": tool.input_schema,
        "output_schema": tool.output_schema,
        "direct_stats": tool.direct_stats,
        "use_count": int(tool.use_count or 0) + pending_count,
        "pending_count": pending_count,
        "last_used_at": iso(last_used),
        "runs_since_audit": tool.runs_since_audit,
        "audit_interval": tool.audit_interval,
        "created_at": iso(tool.created_at),
        "updated_at": iso(tool.updated_at),
    }


def event_dict(event: ConversionEvent) -> dict[str, Any]:
    return {
        "id": event.id,
        "skill_id": event.skill_id,
        "event": event.event,
        "detail": event.detail or {},
        "created_at": iso(event.created_at),
    }


def audit_dict(audit: ToolAudit) -> dict[str, Any]:
    return {
        "id": audit.id,
        "tool_id": audit.tool_id,
        "success": audit.success,
        "reason": audit.reason,
        "script_output": audit.script_output,
        "direct_output": audit.direct_output,
        "tokens_in": audit.tokens_in,
        "tokens_out": audit.tokens_out,
        "created_at": iso(audit.created_at),
    }


def run_dict(run: ConversionRun) -> dict[str, Any]:
    return {
        "id": run.id,
        "trigger": run.trigger,
        "status": run.status,
        "started_at": iso(run.started_at),
        "finished_at": iso(run.finished_at),
        "skills_checked": run.skills_checked,
        "converted": run.converted,
        "not_scriptable": run.not_scriptable,
        "published": run.published,
        "errors": run.errors,
        "detail": run.detail or {},
    }


def llm_call_dict(call: LlmCall) -> dict[str, Any]:
    return {
        "id": call.id,
        "provider": call.provider,
        "model": call.model,
        "purpose": call.purpose,
        "skill_id": call.skill_id,
        "tool_id": call.tool_id,
        "tokens_in": call.tokens_in,
        "tokens_out": call.tokens_out,
        "duration_ms": call.duration_ms,
        "success": call.success,
        "error": call.error,
        "created_at": iso(call.created_at),
    }
