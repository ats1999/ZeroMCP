from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import ConversionEvent, Skill, SkillChunk, SkillInvocation, Tool, ToolChunk
from app.services import config_service
from app.services.embeddings import get_embedding_service, skill_chunks_for
from app.services.skill_parser import (
    ParsedSkill,
    SkillFormatError,
    build_bundle,
    hash_bundle,
    parse_skill_md,
    validate_files,
)
from app.storage import get_storage


def add_event(db: Session, skill_id: int, event: str, detail: dict[str, Any] | None = None) -> None:
    db.add(ConversionEvent(skill_id=skill_id, event=event, detail=detail or {}))


def _reset_conversion_fields(skill: Skill) -> None:
    skill.is_scriptable = None
    skill.conversion_state = "idle"
    skill.conversion_reason = None
    skill.conversion_error = None
    skill.last_checked_at = None
    skill.last_conversion_attempt_at = None
    skill.script_key = None
    skill.script_hash = None
    skill.script_version = 0
    skill.input_schema = None
    skill.output_schema = None
    skill.shadow_successes = 0
    skill.shadow_target = 100
    skill.published_tool_id = None
    skill.conversion_stats = None


def register_skill(
    db: Session,
    skill_md: str,
    files: dict[str, str] | None = None,
) -> tuple[Skill, bool]:
    """Register a new skill or replace an existing one with the same name.

    Returns ``(skill, created)``. Re-registering different content disables the
    old compiled tool and resets the conversion pipeline for the new version.
    """
    cfg = config_service.get_all(db)
    parsed: ParsedSkill = parse_skill_md(skill_md)
    parsed.files = validate_files(files or {})
    bundle = build_bundle(parsed)
    digest = hash_bundle(bundle)
    max_mb = int(cfg["skills.max_upload_mb"])
    if len(bundle) > max_mb * 1024 * 1024:
        raise SkillFormatError(f"Skill bundle exceeds the {max_mb} MB limit")

    storage = get_storage()
    bundle_key = f"skills/{parsed.name}/{parsed.version}/{digest[:16]}.zip"
    storage.put_bytes(bundle_key, bundle, "application/zip")

    # Chunk + embed before mutating metadata so provider errors leave the DB untouched.
    chunks_text = skill_chunks_for(
        parsed.name,
        parsed.description,
        parsed.tags,
        parsed.content,
        parsed.files,
        int(cfg["skills.chunk_size"]),
        int(cfg["skills.chunk_overlap"]),
    )
    vectors = get_embedding_service().embed_texts(chunks_text)

    skill = db.scalar(select(Skill).where(Skill.name == parsed.name))
    created = skill is None
    if created:
        skill = Skill(name=parsed.name, slug=parsed.name, bundle_key=bundle_key, hash=digest)
        db.add(skill)

    changed = created or skill.hash != digest
    if not created and changed:
        old_tool = db.scalar(select(Tool).where(Tool.skill_id == skill.id))
        if old_tool is not None:
            db.delete(old_tool)
            db.flush()
        old_script_key = skill.script_key
        if old_script_key:
            try:
                storage.delete(old_script_key)
            except Exception:
                pass

    skill.description = parsed.description
    skill.tags = parsed.tags
    skill.version = parsed.version
    skill.hash = digest
    skill.author = parsed.author
    skill.content = parsed.content
    skill.skill_md = parsed.skill_md
    skill.bundle_key = bundle_key
    skill.file_manifest = [
        {"path": path, "size": len(content.encode("utf-8")), "content_type": "text/plain"}
        for path, content in sorted(parsed.files.items())
    ]
    skill.updated_at = datetime.now(timezone.utc)
    if changed:
        _reset_conversion_fields(skill)
    db.flush()

    db.execute(delete(SkillChunk).where(SkillChunk.skill_id == skill.id))
    for index, (chunk, vector) in enumerate(zip(chunks_text, vectors, strict=True)):
        db.add(
            SkillChunk(
                skill_id=skill.id,
                chunk_index=index,
                content=chunk,
                embedding=vector,
            )
        )
    add_event(
        db,
        skill.id,
        "registered" if created else ("updated" if changed else "refreshed"),
        {"version": parsed.version, "hash": digest[:16], "chunks": len(chunks_text)},
    )
    db.commit()
    db.refresh(skill)
    return skill, created


def delete_skill(db: Session, skill: Skill) -> None:
    storage = get_storage()
    tool = db.scalar(select(Tool).where(Tool.skill_id == skill.id))
    if tool is not None:
        db.delete(tool)
        db.flush()
    keys = [skill.bundle_key, skill.script_key]
    db.delete(skill)
    db.commit()
    for key in keys:
        if key:
            try:
                storage.delete(key)
            except Exception:
                pass


def _p90(values: list[int]) -> float:
    ordered = sorted(values)
    index = min(len(ordered) - 1, math.ceil(0.9 * len(ordered)) - 1)
    return float(ordered[index])


def summarize_numbers(values: list[int]) -> dict[str, Any]:
    if not values:
        return {"avg": None, "min": None, "max": None, "p90": None}
    return {
        "avg": round(sum(values) / len(values), 2),
        "min": min(values),
        "max": max(values),
        "p90": round(_p90(values), 2),
    }


def compute_direct_stats(db: Session, skill_id: int, sample_size: int = 100) -> dict[str, Any]:
    """Avg/min/max/p90 for token in, token out and latency over the last N direct runs."""
    rows = db.execute(
        select(
            SkillInvocation.tokens_in,
            SkillInvocation.tokens_out,
            SkillInvocation.latency_ms,
        )
        .where(
            SkillInvocation.skill_id == skill_id,
            SkillInvocation.execution_mode == "direct",
            SkillInvocation.success.is_(True),
        )
        .order_by(SkillInvocation.created_at.desc(), SkillInvocation.id.desc())
        .limit(sample_size)
    ).all()
    tokens_in = [int(row[0]) for row in rows]
    tokens_out = [int(row[1]) for row in rows]
    latency = [int(row[2]) for row in rows]
    total = [a + b for a, b in zip(tokens_in, tokens_out, strict=True)]
    return {
        "sample_size": len(rows),
        "window": sample_size,
        "tokens_in": summarize_numbers(tokens_in),
        "tokens_out": summarize_numbers(tokens_out),
        "total_tokens": summarize_numbers(total),
        "latency_ms": summarize_numbers(latency),
        "computed_at": datetime.now(timezone.utc).isoformat(),
    }
