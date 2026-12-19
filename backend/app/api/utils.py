from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import SkillInvocation
from app.services.usage_buffers import skill_invocation_buffer


def skill_usage_map(db: Session) -> dict[int, dict[str, Any]]:
    rows = db.execute(
        select(
            SkillInvocation.skill_id,
            func.count(SkillInvocation.id),
            func.max(SkillInvocation.created_at),
        ).group_by(SkillInvocation.skill_id)
    ).all()
    usage = {
        int(skill_id): {"use_count": int(count), "last_used_at": last_used}
        for skill_id, count, last_used in rows
    }
    for skill_id, pending in skill_invocation_buffer.pending_by_skill().items():
        entry = usage.setdefault(skill_id, {"use_count": 0, "last_used_at": None})
        entry["use_count"] += int(pending["count"])
        if entry["last_used_at"] is None or pending["last_used_at"] > entry["last_used_at"]:
            entry["last_used_at"] = pending["last_used_at"]
    return usage
