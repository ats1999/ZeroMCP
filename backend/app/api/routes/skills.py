from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.api.schemas import RunSkillRequest, SkillCreateRequest, SkillInvocationRequest
from app.api.utils import skill_usage_map
from app.database import get_db
from app.models import ConversionEvent, Skill, SkillInvocation, Tool
from app.serializers import event_dict, iso, skill_detail, skill_summary, tool_summary
from app.services import config_service, conversion_service, tool_service
from app.services.embeddings import EmbeddingError
from app.services.llm_service import LLMError, LLMNotConfigured
from app.services.search_service import search_skills
from app.services.skill_parser import SkillFormatError, parse_bundle_zip
from app.services.skills_service import (
    compute_direct_stats,
    delete_skill,
    register_skill,
)
from app.services.tool_service import ToolExecutionError, ToolInputError
from app.services.usage_buffers import skill_invocation_buffer
from app.storage import get_storage

router = APIRouter(prefix="/skills", tags=["skills"])


def _not_found(skill_id: int) -> HTTPException:
    return HTTPException(status_code=404, detail=f"Skill {skill_id} was not found")


def _registration_error(exc: Exception) -> HTTPException:
    if isinstance(exc, SkillFormatError):
        return HTTPException(status_code=422, detail=str(exc))
    if isinstance(exc, EmbeddingError):
        return HTTPException(status_code=502, detail=str(exc))
    if isinstance(exc, IntegrityError):
        return HTTPException(status_code=409, detail="A skill with this name already exists")
    return HTTPException(status_code=400, detail=str(exc))


@router.post("", status_code=status.HTTP_201_CREATED)
def create_skill(payload: SkillCreateRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        skill, created = register_skill(db, payload.skill_md, payload.files)
    except Exception as exc:
        raise _registration_error(exc) from exc
    return {
        "created": created,
        "message": "Skill registered" if created else "Skill updated",
        "skill": skill_summary(skill),
    }


@router.post("/upload")
async def upload_skill(
    file: UploadFile = File(..., description="A SKILL.md file or a ZIP bundle containing SKILL.md"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    cfg = config_service.get_all(db)
    max_mb = int(cfg["skills.max_upload_mb"])
    data = await file.read(max_mb * 1024 * 1024 + 1)
    if len(data) > max_mb * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"Skill upload exceeds the {max_mb} MB limit")
    filename = (file.filename or "").lower()
    try:
        if filename.endswith(".zip") or data[:4] == b"PK\x03\x04":
            skill_md, files = parse_bundle_zip(data, max_mb)
        else:
            try:
                skill_md = data.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise SkillFormatError("SKILL.md must be UTF-8 text") from exc
            files = {}
        skill, created = await run_in_threadpool(register_skill, db, skill_md, files)
    except Exception as exc:
        raise _registration_error(exc) from exc
    return {
        "created": created,
        "message": "Skill registered" if created else "Skill updated",
        "skill": skill_summary(skill),
    }


@router.get("/search")
def search(
    q: str = Query(default="", description="Plain-text search query"),
    tags: list[str] | None = Query(default=None, description="Repeat the tags query parameter"),
    limit: int | None = Query(default=None, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return search_skills(db, q=q, tags=tags, limit=limit, offset=offset)
    except EmbeddingError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("")
def list_skills(
    q: str = Query(default=""),
    tags: list[str] | None = Query(default=None),
    state: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if q.strip() or tags:
        result = search_skills(db, q=q, tags=tags, limit=limit, offset=offset)
        if state:
            result["items"] = [item for item in result["items"] if item["conversion_state"] == state]
        return result
    stmt = select(Skill)
    count_stmt = select(func.count(Skill.id))
    if state:
        stmt = stmt.where(Skill.conversion_state == state)
        count_stmt = count_stmt.where(Skill.conversion_state == state)
    total = int(db.scalar(count_stmt) or 0)
    skills = db.scalars(
        stmt.order_by(Skill.updated_at.desc(), Skill.id.desc()).limit(limit).offset(offset)
    ).all()
    usage = skill_usage_map(db)
    items = []
    for skill in skills:
        entry = usage.get(skill.id, {})
        items.append(
            skill_summary(skill, use_count=entry.get("use_count"), last_used_at=entry.get("last_used_at"))
        )
    return {"total": total, "limit": limit, "offset": offset, "items": items}


@router.get("/{skill_id}")
def get_skill(skill_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    skill = db.get(Skill, skill_id)
    if skill is None:
        raise _not_found(skill_id)
    usage = skill_usage_map(db).get(skill.id, {})
    data = skill_detail(
        skill, use_count=usage.get("use_count"), last_used_at=usage.get("last_used_at")
    )
    recent = db.scalars(
        select(SkillInvocation)
        .where(SkillInvocation.skill_id == skill.id)
        .order_by(SkillInvocation.created_at.desc(), SkillInvocation.id.desc())
        .limit(20)
    ).all()
    data["recent_invocations"] = [
        {
            "id": row.id,
            "agent_id": row.agent_id,
            "execution_mode": row.execution_mode,
            "success": row.success,
            "tokens_in": row.tokens_in,
            "tokens_out": row.tokens_out,
            "latency_ms": row.latency_ms,
            "error": row.error,
            "created_at": iso(row.created_at),
        }
        for row in recent
    ]
    event_rows = db.scalars(
        select(ConversionEvent)
        .where(ConversionEvent.skill_id == skill.id)
        .order_by(ConversionEvent.created_at.desc(), ConversionEvent.id.desc())
        .limit(20)
    ).all()
    data["events"] = [event_dict(event) for event in event_rows]
    data["direct_stats"] = compute_direct_stats(db, skill.id, sample_size=100)
    data["pending_invocations"] = skill_invocation_buffer.pending_count(skill.id)
    tool = db.scalar(select(Tool).where(Tool.skill_id == skill.id))
    data["tool"] = tool_service.tool_with_pending(tool) if tool else None
    return data


@router.delete("/{skill_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_skill(skill_id: int, db: Session = Depends(get_db)) -> Response:
    skill = db.get(Skill, skill_id)
    if skill is None:
        raise _not_found(skill_id)
    delete_skill(db, skill)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{skill_id}/bundle")
def download_bundle(skill_id: int, db: Session = Depends(get_db)) -> Response:
    skill = db.get(Skill, skill_id)
    if skill is None:
        raise _not_found(skill_id)
    try:
        data = get_storage().get_bytes(skill.bundle_key)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Skill bundle is missing from storage") from exc
    filename = f"{skill.name}-{skill.version}.zip"
    return Response(
        content=data,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/{skill_id}/script")
def download_script(skill_id: int, db: Session = Depends(get_db)) -> Response:
    skill = db.get(Skill, skill_id)
    if skill is None:
        raise _not_found(skill_id)
    if not skill.script_key:
        raise HTTPException(status_code=404, detail="This skill has no compiled script yet")
    try:
        data = get_storage().get_bytes(skill.script_key)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Compiled script is missing from storage") from exc
    return Response(
        content=data,
        media_type="text/x-python",
        headers={"Content-Disposition": f'attachment; filename="{skill.name}-tool.py"'},
    )


@router.post("/{skill_id}/invocations", status_code=status.HTTP_202_ACCEPTED)
def record_invocation(
    skill_id: int, payload: SkillInvocationRequest, db: Session = Depends(get_db)
) -> dict[str, Any]:
    skill = db.get(Skill, skill_id)
    if skill is None:
        raise _not_found(skill_id)
    skill_invocation_buffer.record(
        skill_id=skill.id,
        agent_id=payload.agent_id,
        execution_mode=payload.execution_mode,
        success=payload.success,
        tokens_in=payload.tokens_in,
        tokens_out=payload.tokens_out,
        latency_ms=payload.latency_ms,
        error=payload.error,
    )
    return {
        "status": "buffered",
        "skill_id": skill.id,
        "pending": skill_invocation_buffer.pending_count(skill.id),
    }


@router.post("/{skill_id}/run")
def run_skill(
    skill_id: int,
    payload: RunSkillRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    skill = db.get(Skill, skill_id)
    if skill is None:
        raise _not_found(skill_id)
    try:
        result = conversion_service.run_skill(db, skill, payload.input, agent_id=payload.agent_id)
    except LLMNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (ToolInputError,) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (ToolExecutionError, LLMError, EmbeddingError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except conversion_service.ToolServiceError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if result.get("audit_due") and result.get("tool_id"):
        tool = db.get(Tool, result["tool_id"])
        if tool is not None and tool.skill_id and conversion_service.is_llm_configured():
            background_tasks.add_task(tool_service.audit_tool_task, tool.id, payload.input)
    return result


@router.post("/{skill_id}/convert")
def convert_skill(
    skill_id: int,
    background_tasks: BackgroundTasks,
    background: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    skill = db.get(Skill, skill_id)
    if skill is None:
        raise _not_found(skill_id)
    if background:
        if conversion_service.is_cycle_running():
            raise HTTPException(status_code=409, detail="A conversion cycle is already running")
        background_tasks.add_task(conversion_service.run_cycle, "manual", skill.id)
        return {"status": "started", "skill_id": skill.id, "background": True}
    return conversion_service.run_cycle(trigger="manual", skill_id=skill.id)
