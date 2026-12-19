from __future__ import annotations

from datetime import datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    ARRAY,
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.config import settings
from app.database import Base

EMBEDDING_DIM = settings.embedding_dimension


class AppConfig(Base):
    __tablename__ = "app_config"

    key: Mapped[str] = mapped_column(String(120), primary_key=True)
    value: Mapped[Any] = mapped_column(JSONB, nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class StoredObject(Base):
    """PostgreSQL BYTEA fallback for the object storage interface."""

    __tablename__ = "stored_objects"

    key: Mapped[str] = mapped_column(String(512), primary_key=True)
    data: Mapped[bytes] = mapped_column(nullable=False)
    content_type: Mapped[str] = mapped_column(String(160), default="application/octet-stream")
    size: Mapped[int] = mapped_column(BigInteger, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Skill(Base):
    __tablename__ = "skills"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False, index=True)
    slug: Mapped[str] = mapped_column(String(140), unique=True, nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    tags: Mapped[list[str]] = mapped_column(
        ARRAY(String(64)), nullable=False, default=list, server_default=text("'{}'::varchar[]")
    )
    version: Mapped[str] = mapped_column(String(64), nullable=False, default="1.0.0")
    hash: Mapped[str] = mapped_column(String(64), nullable=False)
    is_scriptable: Mapped[bool | None] = mapped_column(Boolean, nullable=True, default=None)
    author: Mapped[str | None] = mapped_column(String(120), nullable=True)

    # Source bundle
    content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    skill_md: Mapped[str] = mapped_column(Text, nullable=False, default="")
    bundle_key: Mapped[str] = mapped_column(String(512), nullable=False)
    file_manifest: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)

    # Lifecycle / conversion state
    conversion_state: Mapped[str] = mapped_column(String(32), nullable=False, default="idle", index=True)
    conversion_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    conversion_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_conversion_attempt_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    script_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    script_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    script_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    input_schema: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    output_schema: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    shadow_successes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    shadow_target: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    published_tool_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    conversion_stats: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    chunks: Mapped[list["SkillChunk"]] = relationship(
        back_populates="skill", cascade="all, delete-orphan", passive_deletes=True
    )
    invocations: Mapped[list["SkillInvocation"]] = relationship(
        back_populates="skill", cascade="all, delete-orphan", passive_deletes=True
    )
    events: Mapped[list["ConversionEvent"]] = relationship(
        back_populates="skill", cascade="all, delete-orphan", passive_deletes=True
    )

    __table_args__ = (
        Index("ix_skills_tags", "tags", postgresql_using="gin"),
    )


class SkillChunk(Base):
    __tablename__ = "skill_chunks"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    skill_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("skills.id", ondelete="CASCADE"), nullable=False, index=True
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIM), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    skill: Mapped[Skill] = relationship(back_populates="chunks")

    __table_args__ = (UniqueConstraint("skill_id", "chunk_index", name="uq_skill_chunk_index"),)


class Tool(Base):
    __tablename__ = "tools"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    skill_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("skills.id", ondelete="SET NULL"), nullable=True, unique=True
    )
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False, index=True)
    slug: Mapped[str] = mapped_column(String(140), unique=True, nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    tags: Mapped[list[str]] = mapped_column(
        ARRAY(String(64)), nullable=False, default=list, server_default=text("'{}'::varchar[]")
    )
    version: Mapped[str] = mapped_column(String(64), nullable=False, default="1.0.0")
    input_schema: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    output_schema: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    script_key: Mapped[str] = mapped_column(String(512), nullable=False)
    script_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active", index=True)
    use_count: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    runs_since_audit: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    audit_interval: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    direct_stats: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    source_skill_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    chunks: Mapped[list["ToolChunk"]] = relationship(
        back_populates="tool", cascade="all, delete-orphan", passive_deletes=True
    )
    audits: Mapped[list["ToolAudit"]] = relationship(
        back_populates="tool", cascade="all, delete-orphan", passive_deletes=True
    )

    __table_args__ = (
        Index("ix_tools_tags", "tags", postgresql_using="gin"),
        Index("ix_tools_last_used_at", "last_used_at"),
    )


class ToolChunk(Base):
    __tablename__ = "tool_chunks"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    tool_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("tools.id", ondelete="CASCADE"), nullable=False, index=True
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIM), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    tool: Mapped[Tool] = relationship(back_populates="chunks")

    __table_args__ = (UniqueConstraint("tool_id", "chunk_index", name="uq_tool_chunk_index"),)


class SkillInvocation(Base):
    __tablename__ = "skill_invocations"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    skill_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("skills.id", ondelete="CASCADE"), nullable=False, index=True
    )
    agent_id: Mapped[str | None] = mapped_column(String(200), nullable=True, index=True)
    execution_mode: Mapped[str] = mapped_column(String(24), nullable=False, default="direct")
    success: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    tokens_in: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    tokens_out: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )

    skill: Mapped[Skill] = relationship(back_populates="invocations")


class ToolInvocation(Base):
    """Aggregated tool call counters flushed from memory."""

    __tablename__ = "tool_invocations"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    tool_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("tools.id", ondelete="CASCADE"), nullable=False, index=True
    )
    agent_id: Mapped[str | None] = mapped_column(String(200), nullable=True, index=True)
    is_aggregate: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    count: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    success_count: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    error_count: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    total_duration_ms: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )


class ToolAudit(Base):
    __tablename__ = "tool_audits"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    tool_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("tools.id", ondelete="CASCADE"), nullable=False, index=True
    )
    success: Mapped[bool] = mapped_column(Boolean, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    script_output: Mapped[Any | None] = mapped_column(JSONB, nullable=True)
    direct_output: Mapped[Any | None] = mapped_column(JSONB, nullable=True)
    tokens_in: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    tokens_out: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )

    tool: Mapped[Tool] = relationship(back_populates="audits")


class LlmCall(Base):
    __tablename__ = "llm_calls"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    provider: Mapped[str] = mapped_column(String(40), nullable=False, default="openai_compatible")
    model: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    purpose: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    skill_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True, index=True)
    tool_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True, index=True)
    tokens_in: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    tokens_out: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    success: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )


class ConversionEvent(Base):
    __tablename__ = "conversion_events"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    skill_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("skills.id", ondelete="CASCADE"), nullable=False, index=True
    )
    event: Mapped[str] = mapped_column(String(60), nullable=False)
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )

    skill: Mapped[Skill] = relationship(back_populates="events")


class ConversionRun(Base):
    __tablename__ = "conversion_runs"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    trigger: Mapped[str] = mapped_column(String(24), nullable=False, default="cron")
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    skills_checked: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    converted: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    not_scriptable: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    published: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    errors: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="running")
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
