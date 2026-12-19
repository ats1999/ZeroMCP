"""Non-secret runtime configuration stored in PostgreSQL (key/value)."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AppConfig

# key -> (default, description, type)
DEFAULTS: dict[str, tuple[Any, str, type]] = {
    "conversion.min_uses_per_hour": (
        5,
        "Skill invocations in the last hour needed before the hourly conversion check.",
        int,
    ),
    "conversion.shadow_runs_required": (
        100,
        "Verified script runs required in shadow mode before a tool is published.",
        int,
    ),
    "conversion.generation_retries": (
        3,
        "Extra script generation attempts after the first failed verification.",
        int,
    ),
    "conversion.tool_audit_interval": (
        100,
        "Run a direct-skill comparison after this many tool calls.",
        int,
    ),
    "conversion.max_skills_per_cycle": (
        10,
        "Maximum eligible skills processed in one hourly conversion cycle.",
        int,
    ),
    "conversion.cron_enabled": (
        True,
        "Run the hourly conversion cycle in the background worker.",
        bool,
    ),
    "metrics.skill_flush_seconds": (
        5,
        "Interval for flushing buffered skill invocation records to PostgreSQL.",
        int,
    ),
    "metrics.tool_flush_seconds": (
        300,
        "Interval for flushing in-memory tool call counters to PostgreSQL (default 5 min).",
        int,
    ),
    "search.rrf_k": (60, "Reciprocal rank fusion constant.", int),
    "search.bm25_candidates": (100, "Chunks fetched from BM25 before fusion.", int),
    "search.vector_candidates": (100, "Chunks fetched from pgvector before fusion.", int),
    "search.skill_limit": (10, "Default number of skill search results.", int),
    "search.tool_limit": (100, "Default number of tool search results.", int),
    "search.max_tool_limit": (200, "Maximum number of tool search results.", int),
    "tools.list_limit": (200, "Default number of tools returned by the tool list API.", int),
    "tools.list_max_limit": (500, "Maximum number of tools returned by the tool list API.", int),
    "skills.chunk_size": (1200, "Target characters per skill/tool search chunk.", int),
    "skills.chunk_overlap": (200, "Character overlap between adjacent chunks.", int),
    "skills.max_upload_mb": (10, "Maximum size of a skill bundle in megabytes.", int),
}


def default_config() -> dict[str, Any]:
    return {key: value[0] for key, value in DEFAULTS.items()}


def _coerce(key: str, value: Any) -> Any:
    _, _, expected = DEFAULTS[key]
    if expected is bool:
        if isinstance(value, bool):
            return value
        if isinstance(value, str) and value.strip().lower() in {"true", "false"}:
            return value.strip().lower() == "true"
        raise ValueError(f"{key} must be a boolean")
    if expected is int:
        if isinstance(value, bool):
            raise ValueError(f"{key} must be an integer")
        try:
            number = int(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{key} must be an integer") from exc
        if number < 0:
            raise ValueError(f"{key} must be zero or greater")
        return number
    return value


def ensure_defaults(db: Session) -> None:
    existing = {row.key for row in db.scalars(select(AppConfig)).all()}
    for key, (value, description, _) in DEFAULTS.items():
        if key not in existing:
            db.add(AppConfig(key=key, value=value, description=description))
    db.commit()


def get_value(db: Session, key: str) -> Any:
    row = db.get(AppConfig, key)
    if row is not None:
        return row.value
    if key in DEFAULTS:
        return DEFAULTS[key][0]
    raise KeyError(key)


def get_all(db: Session) -> dict[str, Any]:
    values = default_config()
    for row in db.scalars(select(AppConfig)).all():
        values[row.key] = row.value
    return values


def list_config(db: Session) -> list[dict[str, Any]]:
    rows = {row.key: row for row in db.scalars(select(AppConfig)).all()}
    result: list[dict[str, Any]] = []
    for key, (value, description, expected) in DEFAULTS.items():
        row = rows.get(key)
        result.append(
            {
                "key": key,
                "value": row.value if row else value,
                "default": value,
                "description": description,
                "type": expected.__name__,
                "updated_at": row.updated_at.isoformat() if row and row.updated_at else None,
            }
        )
    return result


def update_values(db: Session, updates: dict[str, Any]) -> dict[str, Any]:
    unknown = [key for key in updates if key not in DEFAULTS]
    if unknown:
        raise ValueError(f"Unknown configuration key(s): {', '.join(unknown)}")
    coerced = {key: _coerce(key, value) for key, value in updates.items()}
    _validate_relations(coerced, get_all(db))
    for key, value in coerced.items():
        row = db.get(AppConfig, key)
        description = DEFAULTS[key][1]
        if row is None:
            db.add(AppConfig(key=key, value=value, description=description))
        else:
            row.value = value
            row.updated_at = datetime.now(timezone.utc)
    db.commit()
    return get_all(db)


def _validate_relations(updates: dict[str, Any], current: dict[str, Any]) -> None:
    merged = {**current, **updates}
    if merged["skills.chunk_overlap"] >= merged["skills.chunk_size"]:
        raise ValueError("skills.chunk_overlap must be smaller than skills.chunk_size")
    if merged["tools.list_limit"] > merged["tools.list_max_limit"]:
        raise ValueError("tools.list_limit must not exceed tools.list_max_limit")
    if merged["search.tool_limit"] > merged["search.max_tool_limit"]:
        raise ValueError("search.tool_limit must not exceed search.max_tool_limit")
    if merged["conversion.shadow_runs_required"] < 1:
        raise ValueError("conversion.shadow_runs_required must be at least 1")
    if merged["metrics.skill_flush_seconds"] < 1 or merged["metrics.tool_flush_seconds"] < 1:
        raise ValueError("Flush intervals must be at least 1 second")
