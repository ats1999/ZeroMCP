from __future__ import annotations

from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.schemas import AuditRequest, InvokeToolRequest
from app.database import get_db
from app.models import Tool, ToolAudit, ToolInvocation
from app.serializers import audit_dict, iso, tool_summary
from app.services import config_service, conversion_service, tool_service
from app.services.embeddings import EmbeddingError
from app.services.llm_service import LLMNotConfigured, is_llm_configured
from app.services.search_service import search_tools
from app.services.tool_service import ToolExecutionError, ToolInputError, ToolNotFoundError
from app.services.usage_buffers import tool_call_buffer

router = APIRouter(prefix="/tools", tags=["tools"])


def _get_tool(db: Session, tool_id: int) -> Tool:
    tool = db.get(Tool, tool_id)
    if tool is None:
        raise HTTPException(status_code=404, detail=f"Tool {tool_id} was not found")
    return tool


@router.get("/search")
def search(
    q: str = Query(default="", description="Plain-text tool search"),
    tags: list[str] | None = Query(default=None),
    limit: int | None = Query(default=None, ge=1),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return search_tools(db, q=q, tags=tags, limit=limit, offset=offset)
    except EmbeddingError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("")
def list_tools(
    q: str = Query(default=""),
    tags: list[str] | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int | None = Query(default=None, ge=1),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    cfg = config_service.get_all(db)
    limit = limit if limit is not None else int(cfg["tools.list_limit"])
    limit = max(1, min(limit, int(cfg["tools.list_max_limit"])))
    if q.strip() or tags:
        result = search_tools(db, q=q, tags=tags, limit=limit)
        if status_filter:
            result["items"] = [item for item in result["items"] if item["status"] == status_filter]
        return result

    stmt = select(Tool)
    count_stmt = select(func.count(Tool.id))
    if status_filter == "all":
        pass
    elif status_filter:
        stmt = stmt.where(Tool.status == status_filter)
        count_stmt = count_stmt.where(Tool.status == status_filter)
    else:
        stmt = stmt.where(Tool.status != "disabled")
        count_stmt = count_stmt.where(Tool.status != "disabled")
    tools = db.scalars(stmt).all()
    pending = tool_call_buffer.pending_map()

    def sort_time(tool: Tool):
        a = tool.last_used_at
        b = pending.get(tool.id, {}).get("last_used_at")
        if a and b:
            return max(a, b)
        return a or b

    tools.sort(key=lambda tool: (sort_time(tool) is None, -(sort_time(tool).timestamp() if sort_time(tool) else 0), tool.name))
    total = int(db.scalar(count_stmt) or 0)
    items = [tool_summary(tool, pending.get(tool.id)) for tool in tools[:limit]]
    return {
        "total": total,
        "limit": limit,
        "offset": 0,
        "items": items,
        "note": f"Default limit {cfg['tools.list_limit']}; maximum {cfg['tools.list_max_limit']}. No pagination.",
    }


@router.get("/{tool_id}")
def get_tool(tool_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    tool = _get_tool(db, tool_id)
    pending = tool_call_buffer.pending_for_tool(tool.id)
    data = tool_summary(tool, pending)
    agg = db.execute(
        select(
            func.coalesce(func.sum(ToolInvocation.count), 0),
            func.coalesce(func.sum(ToolInvocation.success_count), 0),
            func.coalesce(func.sum(ToolInvocation.error_count), 0),
            func.coalesce(func.sum(ToolInvocation.total_duration_ms), 0),
        ).where(
            ToolInvocation.tool_id == tool.id,
            ToolInvocation.is_aggregate.is_(True),
        )
    ).one()
    total_calls = int(agg[0]) + int(pending.get("count", 0))
    successes = int(agg[1]) + int(pending.get("success_count", 0))
    errors = int(agg[2]) + int(pending.get("error_count", 0))
    total_duration = int(agg[3]) + int(pending.get("total_duration_ms", 0))
    data["metrics"] = {
        "total_calls": total_calls,
        "successes": successes,
        "errors": errors,
        "success_rate": round(successes / total_calls, 4) if total_calls else None,
        "avg_duration_ms": round(total_duration / total_calls, 2) if total_calls else None,
    }
    audits = db.scalars(
        select(ToolAudit).where(ToolAudit.tool_id == tool.id).order_by(ToolAudit.created_at.desc()).limit(20)
    ).all()
    audit_total = db.scalar(select(func.count(ToolAudit.id)).where(ToolAudit.tool_id == tool.id)) or 0
    audit_passed = (
        db.scalar(
            select(func.count(ToolAudit.id)).where(ToolAudit.tool_id == tool.id, ToolAudit.success.is_(True))
        )
        or 0
    )
    data["audits"] = [audit_dict(audit) for audit in audits]
    data["audit_summary"] = {
        "total": int(audit_total),
        "passed": int(audit_passed),
        "pass_rate": round(audit_passed / audit_total, 4) if audit_total else None,
    }
    invocations = db.execute(
        select(ToolInvocation)
        .where(
            ToolInvocation.tool_id == tool.id,
            ToolInvocation.is_aggregate.is_(False),
        )
        .order_by(ToolInvocation.created_at.desc())
        .limit(20)
    ).scalars().all()
    data["recent_invocations"] = [
        {
            "id": row.id,
            "agent_id": row.agent_id,
            "count": row.count,
            "success_count": row.success_count,
            "error_count": row.error_count,
            "total_duration_ms": row.total_duration_ms,
            "created_at": iso(row.created_at),
        }
        for row in invocations
    ]
    data["pending"] = {**pending, "last_used_at": iso(pending.get("last_used_at")) if pending.get("last_used_at") else None}
    data["llm_audits_enabled"] = is_llm_configured()
    return data


@router.post("/{tool_id}/invoke")
def invoke_tool(
    tool_id: int,
    payload: InvokeToolRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    tool = _get_tool(db, tool_id)
    if tool.status == "disabled":
        raise HTTPException(status_code=409, detail="This tool is disabled")
    try:
        execution = tool_service.execute_tool(db, tool, payload.input, agent_id=payload.agent_id)
    except ToolInputError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ToolExecutionError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    if execution.audit_due and tool.skill_id and conversion_service.is_llm_configured():
        background_tasks.add_task(tool_service.audit_tool_task, tool.id, payload.input)
    return {
        "status": "ok",
        "tool_id": tool.id,
        "tool_name": tool.name,
        "output": execution.output,
        "duration_ms": execution.duration_ms,
        "agent_id": payload.agent_id,
        "pending_calls": tool_call_buffer.pending_count(tool.id),
        "audit_due": execution.audit_due,
    }


@router.post("/{tool_id}/audit")
def audit_tool(
    tool_id: int,
    payload: AuditRequest,
    background_tasks: BackgroundTasks,
    background: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    tool = _get_tool(db, tool_id)
    if not is_llm_configured():
        raise HTTPException(status_code=503, detail="LLM_API_KEY is not configured")
    if background:
        background_tasks.add_task(tool_service.audit_tool_task, tool.id, payload.input)
        return {"status": "started", "tool_id": tool.id}
    audit = tool_service.audit_tool(db, tool, payload.input)
    db.commit()
    if audit is None:
        raise HTTPException(status_code=409, detail="Tool has no source skill or audit cannot run")
    return audit_dict(audit)


@router.delete("/{tool_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_tool(tool_id: int, db: Session = Depends(get_db)) -> Response:
    tool = _get_tool(db, tool_id)
    tool_service.delete_tool(db, tool)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
