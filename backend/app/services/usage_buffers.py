"""In-memory usage buffers that flush to PostgreSQL.

* Skill invocations are appended and flushed at a configured interval.
* Tool calls are counted in memory both with the agent id and without it
  (per tool), then flushed after the configured interval (default 5 minutes).
"""
from __future__ import annotations

import logging
import threading
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select

from app.database import SessionLocal
from app.models import SkillInvocation, Tool, ToolInvocation

logger = logging.getLogger(__name__)


class SkillInvocationBuffer:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._pending: list[dict[str, Any]] = []
        self.last_flush_at: datetime | None = None
        self.flushed_total = 0

    def record(
        self,
        *,
        skill_id: int,
        agent_id: str | None,
        execution_mode: str = "direct",
        success: bool = True,
        tokens_in: int = 0,
        tokens_out: int = 0,
        latency_ms: int = 0,
        error: str | None = None,
    ) -> None:
        with self._lock:
            self._pending.append(
                {
                    "skill_id": int(skill_id),
                    "agent_id": (agent_id or None) and str(agent_id)[:200],
                    "execution_mode": execution_mode,
                    "success": bool(success),
                    "tokens_in": max(0, int(tokens_in)),
                    "tokens_out": max(0, int(tokens_out)),
                    "latency_ms": max(0, int(latency_ms)),
                    "error": error[:1000] if error else None,
                }
            )

    def pending_count(self, skill_id: int | None = None) -> int:
        with self._lock:
            if skill_id is None:
                return len(self._pending)
            return sum(1 for item in self._pending if item["skill_id"] == skill_id)

    def pending_by_skill(self) -> dict[int, dict[str, Any]]:
        result: dict[int, dict[str, Any]] = {}
        with self._lock:
            now = datetime.now(timezone.utc)
            for item in self._pending:
                entry = result.setdefault(
                    item["skill_id"], {"count": 0, "last_used_at": now, "success": 0}
                )
                entry["count"] += 1
                entry["success"] += 1 if item["success"] else 0
        return result

    def pending_items(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._pending)

    def flush(self) -> int:
        with self._lock:
            if not self._pending:
                self.last_flush_at = datetime.now(timezone.utc)
                return 0
            batch, self._pending = self._pending, []
        try:
            with SessionLocal() as db:
                db.add_all([SkillInvocation(**item) for item in batch])
                db.commit()
            self.flushed_total += len(batch)
            self.last_flush_at = datetime.now(timezone.utc)
            return len(batch)
        except Exception:
            logger.exception("Skill invocation flush failed; keeping records buffered")
            with self._lock:
                self._pending = batch + self._pending
            return 0


class ToolCallBuffer:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        # (tool_id, agent_id) -> counters. agent_id=None is the 'without agent id' aggregate.
        self._counters: dict[tuple[int, str | None], dict[str, Any]] = {}
        self.last_flush_at: datetime | None = None
        self.flushed_total = 0

    @staticmethod
    def _empty(now: datetime) -> dict[str, Any]:
        return {
            "count": 0,
            "success_count": 0,
            "error_count": 0,
            "total_duration_ms": 0,
            "last_used_at": now,
        }

    def record_call(self, *, tool_id: int, agent_id: str | None, success: bool, duration_ms: int) -> None:
        now = datetime.now(timezone.utc)
        agent = (agent_id or None) and str(agent_id)[:200]
        with self._lock:
            keys = [(int(tool_id), None)]
            if agent is not None:
                keys.append((int(tool_id), agent))
            for key in keys:
                entry = self._counters.setdefault(key, self._empty(now))
                entry["count"] += 1
                entry["success_count"] += 1 if success else 0
                entry["error_count"] += 0 if success else 1
                entry["total_duration_ms"] += max(0, int(duration_ms))
                entry["last_used_at"] = now

    def pending_for_tool(self, tool_id: int) -> dict[str, Any]:
        with self._lock:
            entry = self._counters.get((int(tool_id), None))
            return dict(entry) if entry else {"count": 0, "success_count": 0, "error_count": 0}

    def pending_count(self, tool_id: int | None = None) -> int:
        with self._lock:
            if tool_id is not None:
                return int(self._counters.get((int(tool_id), None), {}).get("count", 0))
            return sum(
                int(entry["count"]) for (tid, agent), entry in self._counters.items() if agent is None
            )

    def pending_map(self) -> dict[int, dict[str, Any]]:
        with self._lock:
            return {
                tid: dict(entry)
                for (tid, agent), entry in self._counters.items()
                if agent is None
            }

    def pending_total_errors(self) -> int:
        with self._lock:
            return sum(
                int(entry["error_count"])
                for (tid, agent), entry in self._counters.items()
                if agent is None
            )

    def flush(self) -> int:
        with self._lock:
            if not self._counters:
                self.last_flush_at = datetime.now(timezone.utc)
                return 0
            batch, self._counters = self._counters, {}
        flushed_calls = 0
        try:
            with SessionLocal() as db:
                tool_ids = {tool_id for tool_id, _ in batch}
                tools = {
                    tool.id: tool
                    for tool in db.scalars(select(Tool).where(Tool.id.in_(tool_ids))).all()
                }
                for (tool_id, agent_id), entry in batch.items():
                    tool = tools.get(tool_id)
                    if tool is None:
                        continue  # tool was deleted while calls were buffered
                    db.add(
                        ToolInvocation(
                            tool_id=tool_id,
                            agent_id=agent_id,
                            is_aggregate=agent_id is None,
                            count=entry["count"],
                            success_count=entry["success_count"],
                            error_count=entry["error_count"],
                            total_duration_ms=entry["total_duration_ms"],
                        )
                    )
                    if agent_id is None:
                        tool.use_count = int(tool.use_count or 0) + int(entry["count"])
                        if tool.last_used_at is None or entry["last_used_at"] > tool.last_used_at:
                            tool.last_used_at = entry["last_used_at"]
                        flushed_calls += int(entry["count"])
                for tool in tools.values():
                    tool.runs_since_audit = int(tool.use_count or 0) % max(1, int(tool.audit_interval or 1))
                db.commit()
            self.flushed_total += flushed_calls
            self.last_flush_at = datetime.now(timezone.utc)
            return flushed_calls
        except Exception:
            logger.exception("Tool call flush failed; keeping counters buffered")
            with self._lock:
                for key, entry in batch.items():
                    current = self._counters.get(key)
                    if current is None:
                        self._counters[key] = entry
                    else:
                        for field in ("count", "success_count", "error_count", "total_duration_ms"):
                            current[field] += entry[field]
                        current["last_used_at"] = max(current["last_used_at"], entry["last_used_at"])
            return 0


skill_invocation_buffer = SkillInvocationBuffer()
tool_call_buffer = ToolCallBuffer()
