from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class SkillCreateRequest(BaseModel):
    skill_md: str = Field(..., description="SKILL.md contents including YAML frontmatter")
    files: dict[str, str] = Field(default_factory=dict, description="Supporting UTF-8 text files")


class SkillInvocationRequest(BaseModel):
    agent_id: str | None = Field(default=None, max_length=200)
    execution_mode: Literal["direct", "script", "shadow", "verification"] = "direct"
    success: bool = True
    tokens_in: int = Field(default=0, ge=0)
    tokens_out: int = Field(default=0, ge=0)
    latency_ms: int = Field(default=0, ge=0)
    error: str | None = Field(default=None, max_length=2000)


class RunSkillRequest(BaseModel):
    input: Any = Field(default_factory=dict)
    agent_id: str | None = Field(default=None, max_length=200)


class InvokeToolRequest(BaseModel):
    input: Any = Field(default_factory=dict)
    agent_id: str | None = Field(default=None, max_length=200)


class ConfigUpdateRequest(BaseModel):
    values: dict[str, Any]


class AuditRequest(BaseModel):
    input: Any = Field(default_factory=dict)


class ConversionTriggerRequest(BaseModel):
    skill_id: int | None = None
    background: bool = False
