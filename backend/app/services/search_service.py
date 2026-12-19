"""Hybrid search: pg_search BM25 + pgvector cosine -> reciprocal rank fusion."""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy import ARRAY, String, bindparam, select, text
from sqlalchemy.orm import Session

from app.models import Skill, Tool
from app.serializers import skill_summary, tool_summary
from app.services import config_service
from app.services.embeddings import get_embedding_service
from app.services.skill_parser import TAG_CLEAN_RE
from app.services.usage_buffers import skill_invocation_buffer, tool_call_buffer


def normalize_tags(tags: list[str] | None) -> list[str]:
    cleaned: list[str] = []
    for raw in tags or []:
        for piece in str(raw).split(","):
            tag = TAG_CLEAN_RE.sub("-", piece.strip().lower()).strip("-._")[:40]
            if tag and tag not in cleaned:
                cleaned.append(tag)
    return cleaned


def _vector_literal(vector: list[float]) -> str:
    return "[" + ",".join(f"{value:.7f}" for value in vector) + "]"


def _snippet(content: str, limit: int = 320) -> str:
    flat = re.sub(r"\s+", " ", content).strip()
    return flat if len(flat) <= limit else flat[: limit - 1].rstrip() + "…"


def _rrf_entries(
    db: Session,
    *,
    chunk_table: str,
    entity_column: str,
    entity_table: str,
    q: str,
    tags: list[str],
    cfg: dict[str, Any],
    extra_where: str = "",
) -> dict[int, dict[int, dict[str, Any]]]:
    """Return ``{entity_id: {chunk_id: ranking-data}}`` from both retrievers."""
    candidates = max(1, int(cfg["search.bm25_candidates"]))
    k = max(1, int(cfg["search.rrf_k"]))
    tag_sql = "(:has_tags = false OR e.tags @> :tags)"
    extra = f" AND {extra_where}" if extra_where else ""

    bm25_sql = text(
        f"""
        SELECT c.id AS chunk_id, c.{entity_column} AS entity_id, c.chunk_index,
               c.content AS content, pdb.score(c.id) AS score
        FROM {chunk_table} c
        JOIN {entity_table} e ON e.id = c.{entity_column}
        WHERE (c.content ||| :q) AND {tag_sql}{extra}
        ORDER BY score DESC
        LIMIT :candidates
        """
    ).bindparams(bindparam("tags", type_=ARRAY(String)))
    vector_sql = text(
        f"""
        SELECT c.id AS chunk_id, c.{entity_column} AS entity_id, c.chunk_index,
               c.content AS content,
               1 - (c.embedding <=> CAST(:vec AS vector)) AS score
        FROM {chunk_table} c
        JOIN {entity_table} e ON e.id = c.{entity_column}
        WHERE {tag_sql}{extra}
        ORDER BY c.embedding <=> CAST(:vec AS vector) ASC
        LIMIT :candidates
        """
    ).bindparams(bindparam("tags", type_=ARRAY(String)))

    params: dict[str, Any] = {
        "q": q,
        "has_tags": bool(tags),
        "tags": tags,
        "candidates": candidates,
    }
    per_chunk: dict[int, dict[int, dict[str, Any]]] = {}

    bm25_rows = db.execute(bm25_sql, params).mappings().all()
    for rank, row in enumerate(bm25_rows, start=1):
        chunks = per_chunk.setdefault(int(row["entity_id"]), {})
        entry = chunks.setdefault(
            int(row["chunk_id"]),
            {
                "chunk_id": int(row["chunk_id"]),
                "chunk_index": int(row["chunk_index"]),
                "content": row["content"],
                "rrf": 0.0,
                "bm25_rank": None,
                "bm25_score": None,
                "vector_rank": None,
                "vector_score": None,
            },
        )
        entry["rrf"] += 1.0 / (k + rank)
        entry["bm25_rank"] = rank
        entry["bm25_score"] = float(row["score"])

    if q:
        query_vector = get_embedding_service().embed_query(q)
        params["vec"] = _vector_literal(query_vector)
        vector_rows = db.execute(vector_sql, params).mappings().all()
        for rank, row in enumerate(vector_rows, start=1):
            chunks = per_chunk.setdefault(int(row["entity_id"]), {})
            entry = chunks.setdefault(
                int(row["chunk_id"]),
                {
                    "chunk_id": int(row["chunk_id"]),
                    "chunk_index": int(row["chunk_index"]),
                    "content": row["content"],
                    "rrf": 0.0,
                    "bm25_rank": None,
                    "bm25_score": None,
                    "vector_rank": None,
                    "vector_score": None,
                },
            )
            entry["rrf"] += 1.0 / (k + rank)
            entry["vector_rank"] = rank
            entry["vector_score"] = float(row["score"])
    return per_chunk


def _aggregate(per_chunk: dict[int, dict[int, dict[str, Any]]]) -> dict[int, dict[str, Any]]:
    aggregated: dict[int, dict[str, Any]] = {}
    for entity_id, chunks in per_chunk.items():
        ordered = sorted(chunks.values(), key=lambda entry: entry["rrf"], reverse=True)
        best = ordered[0]
        aggregated[entity_id] = {
            "score": round(sum(entry["rrf"] for entry in ordered), 6),
            "matched_chunks": len(ordered),
            "best_chunk": best,
            "bm25_rank": next((e["bm25_rank"] for e in ordered if e["bm25_rank"]), None),
            "vector_rank": next((e["vector_rank"] for e in ordered if e["vector_rank"]), None),
        }
    return aggregated


def _scores_payload(entry: dict[str, Any]) -> dict[str, Any]:
    best = entry.get("best_chunk")
    return {
        "score": entry.get("score", 0.0),
        "matched_chunks": entry.get("matched_chunks", 0),
        "bm25_rank": entry.get("bm25_rank"),
        "vector_rank": entry.get("vector_rank"),
        "bm25_score": best.get("bm25_score") if best else None,
        "vector_score": best.get("vector_score") if best else None,
        "best_chunk_index": best.get("chunk_index") if best else None,
        "snippet": _snippet(best["content"]) if best else None,
    }


def _usage_for_skills(db: Session, skill_ids: list[int]) -> dict[int, dict[str, Any]]:
    if not skill_ids:
        return {}
    from sqlalchemy import func

    from app.models import SkillInvocation

    rows = db.execute(
        select(
            SkillInvocation.skill_id,
            func.count(SkillInvocation.id),
            func.max(SkillInvocation.created_at),
        )
        .where(SkillInvocation.skill_id.in_(skill_ids))
        .group_by(SkillInvocation.skill_id)
    ).all()
    return {
        int(skill_id): {"use_count": int(count), "last_used_at": last_used}
        for skill_id, count, last_used in rows
    }


def search_skills(
    db: Session,
    *,
    q: str = "",
    tags: list[str] | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> dict[str, Any]:
    cfg = config_service.get_all(db)
    query = (q or "").strip()
    clean_tags = normalize_tags(tags)
    limit = limit if limit is not None else int(cfg["search.skill_limit"])
    limit = max(1, min(limit, 100))
    offset = max(0, offset)

    if not query:
        stmt = select(Skill)
        if clean_tags:
            stmt = stmt.where(Skill.tags.contains(clean_tags))
        all_skills = db.scalars(stmt.order_by(Skill.updated_at.desc(), Skill.id.desc())).all()
        total = len(all_skills)
        page = all_skills[offset : offset + limit]
        pending = skill_invocation_buffer.pending_by_skill()
        usage = _usage_for_skills(db, [skill.id for skill in page])
        items = []
        for skill in page:
            pending_entry = pending.get(skill.id, {})
            usage_entry = usage.get(skill.id, {})
            items.append(
                {
                    **skill_summary(
                        skill,
                        use_count=int(usage_entry.get("use_count", 0)) + int(pending_entry.get("count", 0)),
                        last_used_at=usage_entry.get("last_used_at") or pending_entry.get("last_used_at"),
                    ),
                    "score": 0.0,
                    "matched_chunks": 0,
                    "bm25_rank": None,
                    "vector_rank": None,
                    "bm25_score": None,
                    "vector_score": None,
                    "best_chunk_index": None,
                    "snippet": None,
                }
            )
        return {
            "query": query,
            "tags": clean_tags,
            "mode": "filter",
            "limit": limit,
            "offset": offset,
            "total": total,
            "items": items,
        }

    per_chunk = _rrf_entries(
        db,
        chunk_table="skill_chunks",
        entity_column="skill_id",
        entity_table="skills",
        q=query,
        tags=clean_tags,
        cfg=cfg,
    )
    aggregated = _aggregate(per_chunk)
    ranked_ids = sorted(
        aggregated,
        key=lambda entity_id: (
            aggregated[entity_id]["score"],
            aggregated[entity_id]["best_chunk"].get("vector_score") or 0.0,
            aggregated[entity_id]["best_chunk"].get("bm25_score") or 0.0,
        ),
        reverse=True,
    )
    total = len(ranked_ids)
    page_ids = ranked_ids[offset : offset + limit]
    skills = {
        skill.id: skill for skill in db.scalars(select(Skill).where(Skill.id.in_(page_ids))).all()
    }
    pending = skill_invocation_buffer.pending_by_skill()
    usage = _usage_for_skills(db, page_ids)
    items: list[dict[str, Any]] = []
    for entity_id in page_ids:
        skill = skills.get(entity_id)
        if skill is None:
            continue
        pending_entry = pending.get(skill.id, {})
        usage_entry = usage.get(skill.id, {})
        items.append(
            {
                **skill_summary(
                    skill,
                    use_count=int(usage_entry.get("use_count", 0)) + int(pending_entry.get("count", 0)),
                    last_used_at=usage_entry.get("last_used_at") or pending_entry.get("last_used_at"),
                ),
                **_scores_payload(aggregated[entity_id]),
            }
        )
    return {
        "query": query,
        "tags": clean_tags,
        "mode": "hybrid_rrf",
        "limit": limit,
        "offset": offset,
        "total": total,
        "items": items,
    }


def search_tools(
    db: Session,
    *,
    q: str = "",
    tags: list[str] | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> dict[str, Any]:
    cfg = config_service.get_all(db)
    query = (q or "").strip()
    clean_tags = normalize_tags(tags)
    limit = limit if limit is not None else int(cfg["search.tool_limit"])
    limit = max(1, min(limit, int(cfg["search.max_tool_limit"])))
    offset = max(0, offset)
    pending_map = tool_call_buffer.pending_map()

    if not query:
        stmt = select(Tool).where(Tool.status != "disabled")
        if clean_tags:
            stmt = stmt.where(Tool.tags.contains(clean_tags))
        rows = db.scalars(stmt).all()
        rows.sort(
            key=lambda tool: (
                (tool.last_used_at or pending_map.get(tool.id, {}).get("last_used_at")) is None,
                -(
                    (tool.last_used_at or pending_map.get(tool.id, {}).get("last_used_at")).timestamp()
                    if (tool.last_used_at or pending_map.get(tool.id, {}).get("last_used_at"))
                    else 0
                ),
                tool.name,
            )
        )
        total = len(rows)
        items = [
            {
                **tool_summary(tool, pending_map.get(tool.id)),
                "score": 0.0,
                "matched_chunks": 0,
                "bm25_rank": None,
                "vector_rank": None,
                "bm25_score": None,
                "vector_score": None,
                "best_chunk_index": None,
                "snippet": None,
            }
            for tool in rows[offset : offset + limit]
        ]
        return {
            "query": query,
            "tags": clean_tags,
            "mode": "recent",
            "limit": limit,
            "offset": offset,
            "total": total,
            "items": items,
        }

    per_chunk = _rrf_entries(
        db,
        chunk_table="tool_chunks",
        entity_column="tool_id",
        entity_table="tools",
        q=query,
        tags=clean_tags,
        cfg=cfg,
        extra_where="e.status <> 'disabled'",
    )
    aggregated = _aggregate(per_chunk)
    tools = {
        tool.id: tool
        for tool in db.scalars(select(Tool).where(Tool.id.in_(list(aggregated)))).all()
    }
    for tool_id in list(aggregated):
        if tool_id not in tools:
            aggregated.pop(tool_id, None)

    def effective_last_used(tool: Tool):
        pending = pending_map.get(tool.id, {})
        a, b = tool.last_used_at, pending.get("last_used_at")
        if a and b:
            return max(a, b)
        return a or b

    # Requirement: agents get relevant tools ordered by most recent usage first.
    ranked_ids = sorted(
        aggregated,
        key=lambda tool_id: (
            effective_last_used(tools[tool_id]) is None,
            -(effective_last_used(tools[tool_id]).timestamp() if effective_last_used(tools[tool_id]) else 0),
            -aggregated[tool_id]["score"],
        ),
    )
    total = len(ranked_ids)
    page_ids = ranked_ids[offset : offset + limit]
    items = [
        {
            **tool_summary(tools[tool_id], pending_map.get(tool_id)),
            **_scores_payload(aggregated[tool_id]),
        }
        for tool_id in page_ids
    ]
    return {
        "query": query,
        "tags": clean_tags,
        "mode": "hybrid_rrf_recent",
        "limit": limit,
        "offset": offset,
        "total": total,
        "items": items,
    }
