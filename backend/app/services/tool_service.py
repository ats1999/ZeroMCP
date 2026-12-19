"""Compiled tools: publishing, execution, call accounting, periodic audits."""
from __future__ import annotations

import hashlib
import json
import logging
import time
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import Skill, Tool, ToolAudit, ToolChunk, ToolInvocation
from app.serializers import tool_summary
from app.services import config_service
from app.services.embeddings import chunk_text, get_embedding_service
from app.services.llm_service import is_llm_configured
from app.services.schema_utils import validate_against_schema
from app.services.script_runner import ScriptExecutionError, run_python_script
from app.services.skills_service import add_event
from app.services.usage_buffers import tool_call_buffer
from app.storage import get_storage

logger = logging.getLogger(__name__)


class ToolInputError(ValueError):
    pass


class ToolExecutionError(RuntimeError):
    pass


class ToolNotFoundError(LookupError):
    pass


@dataclass
class ToolExecution:
    tool: Tool
    output: Any
    duration_ms: int
    audit_due: bool


def tool_search_chunks(
    *,
    name: str,
    description: str,
    tags: list[str],
    input_schema: dict[str, Any],
    output_schema: dict[str, Any],
    chunk_size: int,
    overlap: int,
) -> list[str]:
    text = "\n\n".join(
        [
            f"Tool: {name}\nDescription: {description}\nTags: {', '.join(tags) if tags else 'none'}",
            "Input schema:\n" + json.dumps(input_schema, indent=2, sort_keys=True),
            "Output schema:\n" + json.dumps(output_schema, indent=2, sort_keys=True),
        ]
    )
    return chunk_text(text, chunk_size, overlap)


def publish_tool(
    db: Session,
    skill: Skill,
    *,
    script_code: str,
    input_schema: dict[str, Any],
    output_schema: dict[str, Any],
    direct_stats: dict[str, Any] | None,
) -> Tool:
    """Create or update the global tool definition for a verified skill script."""
    cfg = config_service.get_all(db)
    storage = get_storage()
    script_hash = hashlib.sha256(script_code.encode("utf-8")).hexdigest()
    script_key = f"scripts/{skill.name}/{uuid.uuid4().hex}.py"
    storage.put_bytes(script_key, script_code.encode("utf-8"), "text/x-python")

    chunks_text = tool_search_chunks(
        name=skill.name,
        description=skill.description,
        tags=list(skill.tags or []),
        input_schema=input_schema,
        output_schema=output_schema,
        chunk_size=int(cfg["skills.chunk_size"]),
        overlap=int(cfg["skills.chunk_overlap"]),
    )
    vectors = get_embedding_service().embed_texts(chunks_text)

    tool = db.scalar(select(Tool).where(Tool.skill_id == skill.id))
    old_script_key = tool.script_key if tool else None
    if tool is None:
        tool = Tool(name=skill.name, slug=skill.name, script_key=script_key, script_hash=script_hash)
        db.add(tool)
    tool.skill_id = skill.id
    tool.name = skill.name
    tool.slug = skill.name
    tool.description = skill.description
    tool.tags = list(skill.tags or [])
    tool.version = skill.version
    tool.input_schema = input_schema
    tool.output_schema = output_schema
    tool.script_key = script_key
    tool.script_hash = script_hash
    tool.status = "active"
    tool.use_count = 0
    tool.last_used_at = None
    tool.runs_since_audit = 0
    tool.audit_interval = int(cfg["conversion.tool_audit_interval"])
    tool.direct_stats = direct_stats
    tool.source_skill_name = skill.name
    db.flush()

    db.execute(delete(ToolChunk).where(ToolChunk.tool_id == tool.id))
    for index, (chunk, vector) in enumerate(zip(chunks_text, vectors, strict=True)):
        db.add(ToolChunk(tool_id=tool.id, chunk_index=index, content=chunk, embedding=vector))

    skill.script_key = script_key
    skill.script_hash = script_hash
    skill.script_version = int(skill.script_version or 0) + 1
    skill.input_schema = input_schema
    skill.output_schema = output_schema
    skill.published_tool_id = tool.id
    skill.conversion_state = "published"
    skill.conversion_stats = direct_stats
    skill.conversion_error = None
    db.flush()

    if old_script_key and old_script_key != script_key:
        try:
            storage.delete(old_script_key)
        except Exception:
            logger.warning("Could not delete old script object %s", old_script_key, exc_info=True)
    return tool


def delete_tool(db: Session, tool: Tool) -> None:
    storage = get_storage()
    skill = db.get(Skill, tool.skill_id) if tool.skill_id else None
    key = tool.script_key
    name = tool.name
    db.delete(tool)
    if skill is not None:
        skill.published_tool_id = None
        if skill.script_key:
            skill.conversion_state = "shadow"
            skill.shadow_successes = 0
        else:
            skill.conversion_state = "idle"
    skill_id = skill.id if skill else None
    db.commit()
    if key:
        try:
            storage.delete(key)
        except Exception:
            logger.warning("Could not delete script object %s", key, exc_info=True)
    if skill_id is not None:
        with SessionLocal() as session:
            add_event(session, skill_id, "tool_deleted", {"tool": name})
            session.commit()


def _record_call(tool: Tool, *, agent_id: str | None, success: bool, duration_ms: int) -> bool:
    """Record the call and return True when a periodic audit is due."""
    tool_call_buffer.record_call(
        tool_id=tool.id, agent_id=agent_id, success=success, duration_ms=duration_ms
    )
    sequence = int(tool.use_count or 0) + tool_call_buffer.pending_count(tool.id)
    interval = max(1, int(tool.audit_interval or 1))
    return interval > 0 and sequence % interval == 0


def execute_tool(
    db: Session,
    tool: Tool,
    input_data: Any,
    *,
    agent_id: str | None = None,
) -> ToolExecution:
    """Validate input, execute the stored script, and record the call."""
    errors = validate_against_schema(input_data, tool.input_schema)
    if errors:
        _record_call(tool, agent_id=agent_id, success=False, duration_ms=0)
        raise ToolInputError("; ".join(errors[:5]))

    try:
        script_code = get_storage().get_bytes(tool.script_key).decode("utf-8")
    except FileNotFoundError as exc:
        _record_call(tool, agent_id=agent_id, success=False, duration_ms=0)
        raise ToolExecutionError("Tool script is missing from storage") from exc

    started = time.perf_counter()
    try:
        run = run_python_script(script_code, input_data)
        output_errors = validate_against_schema(run.output, tool.output_schema)
        if output_errors:
            raise ToolExecutionError("Tool output does not match its schema: " + "; ".join(output_errors[:5]))
    except (ScriptExecutionError, ToolExecutionError) as exc:
        duration = int((time.perf_counter() - started) * 1000)
        _record_call(tool, agent_id=agent_id, success=False, duration_ms=duration)
        raise ToolExecutionError(str(exc)) from exc

    audit_due = _record_call(tool, agent_id=agent_id, success=True, duration_ms=run.duration_ms)
    return ToolExecution(tool=tool, output=run.output, duration_ms=run.duration_ms, audit_due=audit_due)


def find_tool(db: Session, identifier: str | int) -> Tool:
    if isinstance(identifier, int) or str(identifier).isdigit():
        tool = db.get(Tool, int(identifier))
    else:
        tool = db.scalar(select(Tool).where(Tool.slug == str(identifier)))
    if tool is None:
        raise ToolNotFoundError(f"Tool {identifier!r} was not found")
    return tool


def audit_tool(db: Session, tool: Tool, input_data: Any) -> ToolAudit | None:
    """Run the direct skill and compare its output with the script output."""
    if not is_llm_configured():
        return None
    if tool.skill_id is None:
        return None
    skill = db.get(Skill, tool.skill_id)
    if skill is None:
        return None

    from app.services import conversion_service  # local import to avoid a module cycle

    script_output: Any = None
    script_ok = True
    script_error = ""
    try:
        code = get_storage().get_bytes(tool.script_key).decode("utf-8")
        script_output = run_python_script(code, input_data).output
        errors = validate_against_schema(script_output, tool.output_schema)
        if errors:
            script_ok = False
            script_error = "; ".join(errors[:4])
    except Exception as exc:
        script_ok = False
        script_error = str(exc)[:500]

    tokens_in = 0
    tokens_out = 0
    direct_output: Any = None
    reason = ""
    success = False
    if not script_ok:
        reason = f"Script failed during audit: {script_error}"
        add_event(db, skill.id, "audit_script_failed", {"tool_id": tool.id, "error": script_error})
    else:
        try:
            direct = conversion_service.execute_skill_direct(
                db,
                skill,
                input_data,
                agent_id="system:audit",
                purpose="audit.direct",
                invocation_mode="verification",
            )
            direct_output = direct["output"]
            tokens_in += direct["tokens_in"]
            tokens_out += direct["tokens_out"]
            comparison = conversion_service.compare_outputs(
                db,
                skill,
                input_data,
                script_output,
                direct_output,
                tool_id=tool.id,
                purpose="audit.compare",
            )
            tokens_in += comparison["tokens_in"]
            tokens_out += comparison["tokens_out"]
            success = bool(comparison["match"])
            reason = comparison.get("reason") or ("Outputs match" if success else "Outputs differ")
        except Exception as exc:
            reason = f"Direct skill execution or comparison failed: {str(exc)[:400]}"
            add_event(db, skill.id, "audit_error", {"tool_id": tool.id, "error": str(exc)[:500]})

    audit = ToolAudit(
        tool_id=tool.id,
        success=success,
        reason=reason,
        script_output=script_output,
        direct_output=direct_output,
        tokens_in=tokens_in,
        tokens_out=tokens_out,
    )
    db.add(audit)
    tool.runs_since_audit = 0
    if success:
        tool.status = "active"
    else:
        tool.status = "degraded"
    add_event(
        db,
        skill.id,
        "audit_passed" if success else "audit_failed",
        {"tool_id": tool.id, "reason": reason[:300]},
    )
    db.flush()
    return audit


def audit_tool_task(tool_id: int, input_data: Any) -> None:
    try:
        with SessionLocal() as db:
            tool = db.get(Tool, tool_id)
            if tool is None:
                return
            audit_tool(db, tool, input_data)
            db.commit()
    except Exception:
        logger.exception("Scheduled tool audit failed for tool %s", tool_id)


def tool_with_pending(tool: Tool) -> dict[str, Any]:
    return tool_summary(tool, tool_call_buffer.pending_for_tool(tool.id))
