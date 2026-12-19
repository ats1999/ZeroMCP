"""In-process background workers.

A single uvicorn worker is expected. Buffers are in-memory, so do not run
multiple application replicas without moving the buffers to a shared store.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from app.database import SessionLocal
from app.services import config_service, conversion_service
from app.services.usage_buffers import skill_invocation_buffer, tool_call_buffer

logger = logging.getLogger(__name__)

_scheduler_state: dict[str, Any] = {
    "last_attempt_at": None,
    "next_run_at": None,
    "last_error": None,
    "scheduled_runs": 0,
}
_tasks: list[asyncio.Task] = []
_stopping = asyncio.Event()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def get_scheduler_state() -> dict[str, Any]:
    return {
        "last_attempt_at": _scheduler_state["last_attempt_at"].isoformat()
        if _scheduler_state["last_attempt_at"]
        else None,
        "next_run_at": _scheduler_state["next_run_at"].isoformat()
        if _scheduler_state["next_run_at"]
        else None,
        "last_error": _scheduler_state["last_error"],
        "scheduled_runs": _scheduler_state["scheduled_runs"],
    }


async def _skill_flush_loop() -> None:
    while not _stopping.is_set():
        try:
            with SessionLocal() as db:
                interval = max(1, int(config_service.get_value(db, "metrics.skill_flush_seconds")))
            try:
                await asyncio.wait_for(_stopping.wait(), timeout=interval)
            except asyncio.TimeoutError:
                pass
            if _stopping.is_set():
                break
            flushed = await asyncio.to_thread(skill_invocation_buffer.flush)
            if flushed:
                logger.debug("Flushed %s skill invocations", flushed)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Skill invocation flush loop failed")
            await asyncio.sleep(5)


async def _tool_flush_loop() -> None:
    while not _stopping.is_set():
        try:
            with SessionLocal() as db:
                interval = max(1, int(config_service.get_value(db, "metrics.tool_flush_seconds")))
            try:
                await asyncio.wait_for(_stopping.wait(), timeout=interval)
            except asyncio.TimeoutError:
                pass
            if _stopping.is_set():
                break
            flushed = await asyncio.to_thread(tool_call_buffer.flush)
            if flushed:
                logger.debug("Flushed %s tool calls", flushed)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Tool call flush loop failed")
            await asyncio.sleep(5)


async def _conversion_loop() -> None:
    # Give the API a moment to start, then run the first cycle. Afterwards run hourly.
    initial_delay = 60
    _scheduler_state["next_run_at"] = _now() + timedelta(seconds=initial_delay)
    try:
        await asyncio.wait_for(_stopping.wait(), timeout=initial_delay)
        return
    except asyncio.TimeoutError:
        pass
    while not _stopping.is_set():
        try:
            with SessionLocal() as db:
                enabled = bool(config_service.get_value(db, "conversion.cron_enabled"))
            _scheduler_state["last_attempt_at"] = _now()
            if enabled:
                summary = await asyncio.to_thread(conversion_service.run_cycle, "cron")
                _scheduler_state["scheduled_runs"] += 1
                _scheduler_state["last_error"] = None
                logger.info("Hourly conversion cycle: %s", summary.get("status"))
            else:
                _scheduler_state["last_error"] = None
                logger.info("Conversion cron is disabled in configuration")
            _scheduler_state["next_run_at"] = _now() + timedelta(hours=1)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.exception("Conversion cron failed")
            _scheduler_state["last_error"] = str(exc)[:500]
            _scheduler_state["next_run_at"] = _now() + timedelta(minutes=5)
        try:
            delay = 300 if _scheduler_state["last_error"] else 3600
            await asyncio.wait_for(_stopping.wait(), timeout=delay)
            if _stopping.is_set():
                break
        except asyncio.TimeoutError:
            pass


def start_workers() -> list[asyncio.Task]:
    global _tasks
    if _tasks:
        return _tasks
    _stopping.clear()
    _tasks = [
        asyncio.create_task(_skill_flush_loop(), name="zeromcp-skill-flush"),
        asyncio.create_task(_tool_flush_loop(), name="zeromcp-tool-flush"),
        asyncio.create_task(_conversion_loop(), name="zeromcp-conversion-cron"),
    ]
    return _tasks


async def stop_workers() -> None:
    global _tasks
    _stopping.set()
    for task in _tasks:
        task.cancel()
    for task in _tasks:
        try:
            await task
        except (asyncio.CancelledError, Exception):
            pass
    _tasks = []
    # Best-effort final flush on shutdown.
    await asyncio.to_thread(skill_invocation_buffer.flush)
    await asyncio.to_thread(tool_call_buffer.flush)
