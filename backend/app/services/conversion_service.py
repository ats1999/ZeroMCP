"""Skill-to-tool conversion pipeline.

States: ``idle`` -> ``analyzing`` -> ``generating`` -> ``shadow`` -> ``published``.
Terminal non-tool state: ``not_scriptable`` (never checked again by the cron).
A transient ``failed`` state is retried on the next eligible hourly cycle.
"""
from __future__ import annotations

import hashlib
import io
import json
import logging
import re
import threading
import time
import uuid
import zipfile
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import ConversionRun, Skill, SkillInvocation, Tool, ToolAudit
from app.serializers import run_dict
from app.services import config_service, tool_service
from app.services.embeddings import EmbeddingError
from app.services.llm_service import (
    LLMError,
    LLMNotConfigured,
    get_llm_service,
    is_llm_configured,
)
from app.services.schema_utils import validate_against_schema
from app.services.script_runner import ScriptExecutionError, run_python_script
from app.services.skills_service import add_event, compute_direct_stats
from app.services.usage_buffers import skill_invocation_buffer
from app.storage import get_storage

logger = logging.getLogger(__name__)

CONVERSION_INTERVAL_HOURS = 1  # fixed by design: the conversion cron runs every hour
_cycle_lock = threading.Lock()
running_lock = threading.Lock()
_running_flag = False

DISALLOWED_SCRIPT_RE = re.compile(
    r"\b(subprocess|socket|urllib|requests|httpx|aiohttp|ftplib|telnetlib|smtplib|ctypes|multiprocessing|"
    r"os\.system|os\.popen|os\.exec\w*|os\.spawn\w*|os\.fork|os\.remove|os\.unlink|os\.rmdir|shutil\.rmtree|"
    r"eval|exec|__import__|importlib)\b"
)

ANALYZE_SYSTEM = """You are the ZeroMCP skill analyst. Decide whether a documented agent skill can be
compiled into a deterministic, self-contained Python script with structured JSON input and output.

A skill IS scriptable when its instructions describe deterministic text/data processing that a
standard-library Python script can do given the inputs (parsing, transforming, validating, formatting,
calculating, extracting, generating structured text, or deterministic file transformations).
A skill is NOT scriptable when it requires live browsing, external APIs not available offline, human
interaction, subjective judgement, open-ended research, or secrets the script cannot receive.

Return ONLY a JSON object with this exact shape:
{
  "scriptable": true | false,
  "reason": "short explanation",
  "input_schema": { ...JSON Schema object for stdin... },
  "output_schema": { ...JSON Schema object for stdout... }
}
Rules for schemas:
- Root type must be "object" with "properties" and "required".
- Describe every field precisely, including nested arrays/objects and enums.
- File inputs/outputs use {"type": "file", "description": "..."} where a file value is
  {"filename": "...", "mime_type": "...", "content_base64": "..."}.
- Keep schemas minimal but complete. When scriptable is false, omit the schemas."""

GENERATE_SYSTEM = """You write production-quality Python 3 tools for ZeroMCP.
Return ONLY a JSON object:
{
  "code": "<complete Python source>",
  "test_input": { ...an input object that satisfies input_schema... },
  "notes": "short explanation"
}

Script contract (must be followed exactly):
- Read one JSON value from sys.stdin (use sys.stdin.read() and json.loads).
- Write ONLY the JSON result to sys.stdout (json.dumps(output, ensure_ascii=False)); no extra prints.
- Use only the Python standard library. No network access, no subprocesses, no environment variables,
  no file system side effects outside a temporary directory, no eval/exec/importlib/ctypes.
- Decode file inputs from content_base64 (or "content" text) and return file outputs as
  {"filename": ..., "mime_type": ..., "content_base64": ...} when the output schema asks for a file.
- Handle edge cases and invalid input by raising a ValueError with a clear message.
- The code must run top-to-bottom when executed as a script (define main() and call it).
- Deterministic output: never use randomness, current time, or network resources.

Follow the skill instructions exactly. test_input must be realistic and valid against input_schema."""

VERIFY_SYSTEM = """You are a strict verifier for ZeroMCP tool outputs. Given a skill's instructions, the
input, and the output produced by a generated Python script, decide whether the output correctly
fulfils the skill for that input. Check correctness, completeness, formatting and schema shape.
Return ONLY JSON: {"valid": true | false, "reason": "short explanation"}."""

COMPARE_SYSTEM = """You compare two outputs produced for the same skill and input.
Label A is the compiled script output. Label B is the direct skill execution output.
Decide whether they are semantically equivalent with respect to the skill instructions (minor
formatting/wording differences are fine; missing or contradictory facts are not).
Return ONLY JSON: {"match": true | false, "reason": "short explanation"}."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _set_running(value: bool) -> None:
    global _running_flag
    with running_lock:
        _running_flag = value


def is_cycle_running() -> bool:
    with running_lock:
        return _running_flag


def _parse_schema(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict) or not raw:
        raise ValueError("schema must be a non-empty JSON object")
    schema = dict(raw)
    schema.setdefault("type", "object")
    if schema.get("type") != "object":
        raise ValueError("root schema type must be 'object'")
    properties = schema.get("properties", {})
    if not isinstance(properties, dict):
        raise ValueError("schema.properties must be an object")
    schema["properties"] = properties
    required = schema.get("required", [])
    if not isinstance(required, list) or any(item not in properties for item in required):
        raise ValueError("schema.required must list fields defined in properties")
    schema["required"] = required
    return schema


def _load_supporting_files(skill: Skill, max_total: int = 20_000) -> dict[str, str]:
    try:
        raw = get_storage().get_bytes(skill.bundle_key)
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            files: dict[str, str] = {}
            total = 0
            for name in archive.namelist():
                if name == "SKILL.md" or name.endswith("/"):
                    continue
                text = archive.read(name).decode("utf-8", errors="replace")
                if total + len(text) > max_total:
                    remaining = max_total - total
                    if remaining <= 0:
                        break
                    text = text[:remaining] + "\n...[truncated]"
                files[name] = text
                total += len(text)
            return files
    except Exception:
        logger.warning("Could not read supporting files for skill %s", skill.name, exc_info=True)
        return {}


def _skill_context(skill: Skill) -> str:
    files = _load_supporting_files(skill)
    parts = [
        f"Skill name: {skill.name}",
        f"Description: {skill.description}",
        f"Tags: {', '.join(skill.tags or []) or 'none'}",
        "Instructions:\n" + skill.content[:40_000],
    ]
    for path, content in files.items():
        parts.append(f"Supporting file `{path}`:\n{content}")
    return "\n\n".join(parts)


def _clean_code(raw: Any) -> str:
    if not isinstance(raw, str):
        raise ValueError("code must be a string")
    code = raw.strip()
    code = re.sub(r"^```(?:python|py)?\s*\n", "", code)
    code = re.sub(r"\n```\s*$", "", code)
    return code.strip() + "\n"


def _validate_generated_code(code: str) -> None:
    if len(code) > 100_000:
        raise ValueError("generated script is too large (max 100,000 characters)")
    if len(code.strip()) < 20:
        raise ValueError("generated script is empty")
    match = DISALLOWED_SCRIPT_RE.search(code)
    if match:
        raise ValueError(f"generated script uses a disallowed API: {match.group(1)}")
    try:
        compile(code, "<zeromcp-tool>", "exec")
    except SyntaxError as exc:
        raise ValueError(f"generated script has a syntax error: {exc}") from exc


def _last_error_message(exc: Exception) -> str:
    return str(exc).strip()[:800] or exc.__class__.__name__


def ask_scriptability(db: Session, skill: Skill) -> dict[str, Any]:
    llm = get_llm_service()
    messages = [
        {"role": "system", "content": ANALYZE_SYSTEM},
        {"role": "user", "content": _skill_context(skill)},
    ]
    last_error: Exception | None = None
    for _ in range(2):
        parsed, result = llm.chat_json(
            messages, purpose="conversion.analyze", skill_id=skill.id, temperature=0.0
        )
        if not isinstance(parsed, dict) or not isinstance(parsed.get("scriptable"), bool):
            last_error = ValueError("analysis response must include a boolean 'scriptable'")
            messages = messages + [
                {"role": "assistant", "content": result.text[:4000]},
                {
                    "role": "user",
                    "content": "That response was invalid. Return the required JSON object with a boolean 'scriptable'.",
                },
            ]
            continue
        if not parsed["scriptable"]:
            return {
                "scriptable": False,
                "reason": str(parsed.get("reason") or "Not deterministic"),
                "input_schema": None,
                "output_schema": None,
            }
        try:
            input_schema = _parse_schema(parsed.get("input_schema"))
            output_schema = _parse_schema(parsed.get("output_schema"))
            return {
                "scriptable": True,
                "reason": str(parsed.get("reason") or "Deterministic skill"),
                "input_schema": input_schema,
                "output_schema": output_schema,
            }
        except ValueError as exc:
            last_error = exc
            messages = messages + [
                {"role": "assistant", "content": result.text[:6000]},
                {
                    "role": "user",
                    "content": f"The schemas were invalid: {exc}. Return corrected complete JSON.",
                },
            ]
    raise LLMError(f"Skill analysis returned invalid output: {last_error}")


def generate_script_attempt(
    db: Session,
    skill: Skill,
    input_schema: dict[str, Any],
    output_schema: dict[str, Any],
    feedback: str | None = None,
) -> dict[str, Any]:
    llm = get_llm_service()
    user_content = (
        _skill_context(skill)
        + "\n\nInput JSON Schema:\n"
        + json.dumps(input_schema, indent=2)
        + "\n\nOutput JSON Schema:\n"
        + json.dumps(output_schema, indent=2)
    )
    if feedback:
        user_content += "\n\nPrevious attempt failed. Fix all issues:\n" + feedback[:4000]
    parsed, _ = llm.chat_json(
        [
            {"role": "system", "content": GENERATE_SYSTEM},
            {"role": "user", "content": user_content},
        ],
        purpose="conversion.generate",
        skill_id=skill.id,
        temperature=0.1,
    )
    if not isinstance(parsed, dict):
        raise ValueError("generation response must be a JSON object")
    code = _clean_code(parsed.get("code"))
    _validate_generated_code(code)
    if "test_input" not in parsed:
        raise ValueError("generation response is missing test_input")
    test_input = parsed["test_input"]
    input_errors = validate_against_schema(test_input, input_schema)
    if input_errors:
        raise ValueError("test_input does not match input_schema: " + "; ".join(input_errors[:5]))
    return {"code": code, "test_input": test_input, "notes": str(parsed.get("notes") or "")[:500]}


def execute_skill_direct(
    db: Session,
    skill: Skill,
    input_data: Any,
    *,
    agent_id: str | None = None,
    purpose: str = "skill.direct",
    invocation_mode: str = "direct",
    record_invocation: bool = True,
) -> dict[str, Any]:
    """Execute a skill directly with an LLM, accounting tokens as a direct invocation."""
    llm = get_llm_service()
    system = (
        "You are executing an agent skill directly. Follow the skill instructions precisely and "
        "return only the result as a JSON value. If the skill would return plain text, return a JSON "
        "object like {\"result\": \"...\"} unless an output schema is provided. Do not include markdown fences."
    )
    user = (
        _skill_context(skill)
        + "\n\nInput:\n"
        + json.dumps(input_data, ensure_ascii=False)
        + "\n\nReturn ONLY valid JSON for the skill output."
    )
    if skill.output_schema:
        user += "\nThe output should follow this JSON Schema:\n" + json.dumps(skill.output_schema, indent=2)
    started = time.perf_counter()
    tokens_in = 0
    tokens_out = 0
    success = False
    error: str | None = None
    try:
        output, result = llm.chat_json(
            [{"role": "system", "content": system}, {"role": "user", "content": user}],
            purpose=purpose,
            skill_id=skill.id,
            temperature=0.0,
        )
        tokens_in, tokens_out = result.tokens_in, result.tokens_out
        success = True
    except LLMError as exc:
        tokens_in, tokens_out = exc.tokens_in, exc.tokens_out
        error = _last_error_message(exc)
        raise
    finally:
        latency_ms = int((time.perf_counter() - started) * 1000)
        if record_invocation:
            skill_invocation_buffer.record(
                skill_id=skill.id,
                agent_id=agent_id or "system",
                execution_mode=invocation_mode,
                success=success,
                tokens_in=tokens_in,
                tokens_out=tokens_out,
                latency_ms=latency_ms,
                error=error,
            )
    return {
        "output": output,
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "latency_ms": int((time.perf_counter() - started) * 1000),
    }


def compare_outputs(
    db: Session,
    skill: Skill,
    input_data: Any,
    script_output: Any,
    direct_output: Any,
    *,
    tool_id: int | None = None,
    purpose: str = "conversion.compare",
) -> dict[str, Any]:
    llm = get_llm_service()
    user = (
        f"Skill: {skill.name}\nDescription: {skill.description}\nInstructions:\n{skill.content[:20_000]}\n\n"
        f"Input:\n{json.dumps(input_data, ensure_ascii=False)[:8000]}\n\n"
        f"Output A (script):\n{json.dumps(script_output, ensure_ascii=False)[:12000]}\n\n"
        f"Output B (direct):\n{json.dumps(direct_output, ensure_ascii=False)[:12000]}\n\n"
        "Return the comparison JSON."
    )
    parsed, result = llm.chat_json(
        [{"role": "system", "content": COMPARE_SYSTEM}, {"role": "user", "content": user}],
        purpose=purpose,
        skill_id=skill.id,
        tool_id=tool_id,
        temperature=0.0,
    )
    if not isinstance(parsed, dict) or not isinstance(parsed.get("match"), bool):
        raise LLMError("comparison response must include a boolean 'match'", result.tokens_in, result.tokens_out)
    return {
        "match": parsed["match"],
        "reason": str(parsed.get("reason") or "")[:1000],
        "tokens_in": result.tokens_in,
        "tokens_out": result.tokens_out,
    }


def verify_script_output(
    db: Session,
    skill: Skill,
    input_data: Any,
    script_output: Any,
    *,
    tool_id: int | None = None,
    purpose: str = "shadow.verify",
) -> dict[str, Any]:
    llm = get_llm_service()
    user = (
        _skill_context(skill)
        + "\n\nInput:\n"
        + json.dumps(input_data, ensure_ascii=False)[:8000]
        + "\n\nOutput produced by the script:\n"
        + json.dumps(script_output, ensure_ascii=False)[:12000]
        + "\n\nVerify the output and return the JSON verdict."
    )
    parsed, result = llm.chat_json(
        [{"role": "system", "content": VERIFY_SYSTEM}, {"role": "user", "content": user}],
        purpose=purpose,
        skill_id=skill.id,
        tool_id=tool_id,
        temperature=0.0,
    )
    if not isinstance(parsed, dict) or not isinstance(parsed.get("valid"), bool):
        raise LLMError("verifier response must include a boolean 'valid'", result.tokens_in, result.tokens_out)
    return {
        "valid": parsed["valid"],
        "reason": str(parsed.get("reason") or "")[:1000],
        "tokens_in": result.tokens_in,
        "tokens_out": result.tokens_out,
    }


def _store_shadow_script(skill: Skill, code: str) -> tuple[str, str]:
    key = f"scripts/{skill.name}/{uuid.uuid4().hex}.py"
    digest = hashlib.sha256(code.encode("utf-8")).hexdigest()
    get_storage().put_bytes(key, code.encode("utf-8"), "text/x-python")
    return key, digest


def attempt_conversion(db: Session, skill: Skill, cfg: dict[str, Any]) -> str:
    """Run analysis, generation/verification and shadow setup for one skill.

    Returns one of: ``shadow``, ``not_scriptable``, ``skipped``, ``error``.
    """
    skill.last_checked_at = _now()
    skill.last_conversion_attempt_at = _now()
    skill.conversion_error = None
    skill.conversion_state = "analyzing"
    add_event(db, skill.id, "analysis_started", {"version": skill.version})
    db.commit()

    try:
        analysis = ask_scriptability(db, skill)
    except LLMNotConfigured as exc:
        skill.conversion_state = "idle" if skill.script_key is None else skill.conversion_state
        skill.conversion_error = str(exc)
        add_event(db, skill.id, "conversion_skipped", {"reason": str(exc)})
        db.commit()
        return "skipped"
    except Exception as exc:
        logger.exception("Skill analysis failed for %s", skill.name)
        skill.conversion_state = "failed"
        skill.conversion_error = _last_error_message(exc)
        skill.is_scriptable = None
        add_event(db, skill.id, "analysis_failed", {"error": skill.conversion_error[:500]})
        db.commit()
        return "error"

    skill.conversion_reason = analysis["reason"]
    add_event(
        db,
        skill.id,
        "analysis_completed",
        {"scriptable": analysis["scriptable"], "reason": analysis["reason"][:500]},
    )

    if not analysis["scriptable"]:
        skill.is_scriptable = False
        skill.conversion_state = "not_scriptable"
        skill.conversion_error = None
        db.commit()
        return "not_scriptable"

    input_schema = analysis["input_schema"]
    output_schema = analysis["output_schema"]
    skill.is_scriptable = True
    skill.input_schema = input_schema
    skill.output_schema = output_schema
    skill.conversion_state = "generating"
    db.commit()

    retries = int(cfg["conversion.generation_retries"])
    feedback: str | None = None
    generated: dict[str, Any] | None = None
    last_error = "No generation attempt was made"
    for attempt in range(1, retries + 2):
        add_event(db, skill.id, "generation_attempt", {"attempt": attempt})
        db.commit()
        try:
            candidate = generate_script_attempt(db, skill, input_schema, output_schema, feedback)
            run = run_python_script(candidate["code"], candidate["test_input"])
            output_errors = validate_against_schema(run.output, output_schema)
            if output_errors:
                raise ValueError("script output does not match output_schema: " + "; ".join(output_errors[:5]))

            # Execute the skill directly and compare the two outputs with an LLM judge.
            direct = execute_skill_direct(
                db,
                skill,
                candidate["test_input"],
                agent_id="system:conversion",
                purpose="conversion.direct",
                invocation_mode="direct",
            )
            comparison = compare_outputs(
                db, skill, candidate["test_input"], run.output, direct["output"]
            )
            if not comparison["match"]:
                raise ValueError(f"verifier rejected script output: {comparison['reason']}")
            generated = candidate
            add_event(
                db,
                skill.id,
                "generation_verified",
                {"attempt": attempt, "verifier": comparison["reason"][:300]},
            )
            db.commit()
            break
        except Exception as exc:
            last_error = _last_error_message(exc)
            feedback = last_error
            add_event(db, skill.id, "generation_rejected", {"attempt": attempt, "error": last_error[:500]})
            db.commit()

    if generated is None:
        skill.is_scriptable = False
        skill.conversion_state = "not_scriptable"
        skill.conversion_error = last_error
        add_event(
            db,
            skill.id,
            "not_scriptable",
            {"reason": f"Script generation failed after {retries + 1} attempts: {last_error[:400]}"},
        )
        db.commit()
        return "not_scriptable"

    script_key, script_hash = _store_shadow_script(skill, generated["code"])
    skill.script_key = script_key
    skill.script_hash = script_hash
    skill.script_version = 1
    skill.conversion_state = "shadow"
    skill.shadow_successes = 0
    skill.shadow_target = int(cfg["conversion.shadow_runs_required"])
    skill.conversion_error = None
    add_event(
        db,
        skill.id,
        "shadow_started",
        {
            "script_hash": script_hash[:16],
            "shadow_target": skill.shadow_target,
            "notes": generated["notes"],
        },
    )
    db.commit()
    return "shadow"


def run_direct_skill(
    db: Session, skill: Skill, input_data: Any, *, agent_id: str | None = None
) -> dict[str, Any]:
    result = execute_skill_direct(
        db,
        skill,
        input_data,
        agent_id=agent_id or "anonymous",
        purpose="skill.direct",
        invocation_mode="direct",
    )
    db.commit()
    return {
        "mode": "direct",
        "output": result["output"],
        "tokens_in": result["tokens_in"],
        "tokens_out": result["tokens_out"],
        "latency_ms": result["latency_ms"],
        "skill_id": skill.id,
        "state": skill.conversion_state,
    }


def run_shadow_skill(
    db: Session,
    skill: Skill,
    input_data: Any,
    *,
    agent_id: str | None = None,
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run the shadow script, verify its output, and publish after N consecutive successes."""
    cfg = cfg or config_service.get_all(db)
    if not skill.script_key:
        raise ToolServiceError("Skill is in shadow state but has no stored script")
    if not is_llm_configured():
        raise LLMNotConfigured("Shadow verification needs LLM_API_KEY")
    errors = validate_against_schema(input_data, skill.input_schema or {})
    if errors:
        raise ToolInputError("; ".join(errors[:5]))

    target = int(cfg["conversion.shadow_runs_required"])
    skill.shadow_target = target
    started = time.perf_counter()
    try:
        code = get_storage().get_bytes(skill.script_key).decode("utf-8")
        run = run_python_script(code, input_data)
        output_errors = validate_against_schema(run.output, skill.output_schema or {})
        if output_errors:
            raise ScriptExecutionError(
                "Shadow script output does not match output_schema: " + "; ".join(output_errors[:5])
            )
    except Exception as exc:
        latency_ms = int((time.perf_counter() - started) * 1000)
        reason = _last_error_message(exc)
        skill.shadow_successes = 0
        add_event(db, skill.id, "shadow_failed", {"reason": reason[:500], "successes_reset": True})
        skill_invocation_buffer.record(
            skill_id=skill.id,
            agent_id=agent_id or "anonymous",
            execution_mode="shadow",
            success=False,
            latency_ms=latency_ms,
            error=reason,
        )
        db.commit()
        raise ToolExecutionError(f"Shadow script failed: {reason}") from exc

    try:
        verdict = verify_script_output(db, skill, input_data, run.output, purpose="shadow.verify")
    except Exception as exc:
        latency_ms = int((time.perf_counter() - started) * 1000)
        reason = _last_error_message(exc)
        skill_invocation_buffer.record(
            skill_id=skill.id,
            agent_id=agent_id or "anonymous",
            execution_mode="shadow",
            success=False,
            latency_ms=latency_ms,
            error=f"Verification error: {reason}",
        )
        add_event(db, skill.id, "shadow_verification_error", {"error": reason[:500]})
        db.commit()
        raise ToolExecutionError(f"Shadow verification failed: {reason}") from exc

    latency_ms = int((time.perf_counter() - started) * 1000)
    if not verdict["valid"]:
        skill.shadow_successes = 0
        skill_invocation_buffer.record(
            skill_id=skill.id,
            agent_id=agent_id or "anonymous",
            execution_mode="shadow",
            success=False,
            tokens_in=verdict["tokens_in"],
            tokens_out=verdict["tokens_out"],
            latency_ms=latency_ms,
            error=verdict["reason"],
        )
        add_event(db, skill.id, "shadow_failed", {"reason": verdict["reason"][:500], "successes_reset": True})
        db.commit()
        raise ToolExecutionError(f"Shadow verification rejected the output: {verdict['reason']}")

    skill.shadow_successes = int(skill.shadow_successes or 0) + 1
    skill_invocation_buffer.record(
        skill_id=skill.id,
        agent_id=agent_id or "anonymous",
        execution_mode="shadow",
        success=True,
        tokens_in=verdict["tokens_in"],
        tokens_out=verdict["tokens_out"],
        latency_ms=latency_ms,
    )
    published = False
    tool_id: int | None = None
    if skill.shadow_successes >= target:
        add_event(
            db,
            skill.id,
            "shadow_completed",
            {"successes": skill.shadow_successes, "target": target},
        )
        db.commit()
        # Flush buffered direct executions so their token stats are included.
        skill_invocation_buffer.flush()
        stats = compute_direct_stats(db, skill.id, sample_size=100)
        try:
            tool = tool_service.publish_tool(
                db,
                skill,
                script_code=get_storage().get_bytes(skill.script_key).decode("utf-8"),
                input_schema=skill.input_schema or {},
                output_schema=skill.output_schema or {},
                direct_stats=stats,
            )
            add_event(
                db,
                skill.id,
                "published",
                {"tool_id": tool.id, "tool_name": tool.name, "direct_stats": stats},
            )
            db.commit()
            published = True
            tool_id = tool.id
        except Exception as exc:
            db.rollback()
            skill = db.get(Skill, skill.id)
            if skill is not None:
                skill.conversion_state = "failed"
                skill.conversion_error = f"Publishing failed: {_last_error_message(exc)}"
                add_event(db, skill.id, "publish_failed", {"error": _last_error_message(exc)[:500]})
                db.commit()
            raise
    else:
        if skill.shadow_successes % 10 == 0 or skill.shadow_successes == 1:
            add_event(
                db,
                skill.id,
                "shadow_progress",
                {"successes": skill.shadow_successes, "target": target},
            )
        db.commit()

    return {
        "mode": "published" if published else "shadow",
        "output": run.output,
        "tokens_in": verdict["tokens_in"],
        "tokens_out": verdict["tokens_out"],
        "latency_ms": latency_ms,
        "verified": True,
        "shadow_successes": skill.shadow_successes,
        "shadow_target": target,
        "published": published,
        "tool_id": tool_id,
        "skill_id": skill.id,
    }


# Local aliases avoid importing tool_service's exception classes at module import time
# (tool_service imports this module lazily inside audit_tool).
from app.services.tool_service import ToolExecutionError, ToolInputError  # noqa: E402


class ToolServiceError(RuntimeError):
    pass


def run_skill(
    db: Session,
    skill: Skill,
    input_data: Any,
    *,
    agent_id: str | None = None,
) -> dict[str, Any]:
    """Run a skill in the mode implied by its current lifecycle state."""
    cfg = config_service.get_all(db)
    if skill.conversion_state == "published" and skill.published_tool_id:
        tool = db.get(Tool, skill.published_tool_id)
        if tool is None:
            skill.published_tool_id = None
            skill.conversion_state = "idle"
            db.commit()
        elif tool.status == "disabled":
            raise ToolServiceError("The compiled tool for this skill is disabled")
        else:
            execution = tool_service.execute_tool(db, tool, input_data, agent_id=agent_id or "anonymous")
            return {
                "mode": "script",
                "output": execution.output,
                "tokens_in": 0,
                "tokens_out": 0,
                "latency_ms": execution.duration_ms,
                "tool_id": tool.id,
                "audit_due": execution.audit_due,
                "skill_id": skill.id,
                "state": skill.conversion_state,
            }
    if skill.conversion_state == "shadow" and skill.script_key:
        return run_shadow_skill(db, skill, input_data, agent_id=agent_id, cfg=cfg)
    return run_direct_skill(db, skill, input_data, agent_id=agent_id)


def _hourly_usage(db: Session, since: datetime) -> dict[int, int]:
    rows = db.execute(
        select(SkillInvocation.skill_id, func.count(SkillInvocation.id))
        .where(SkillInvocation.created_at >= since)
        .group_by(SkillInvocation.skill_id)
    ).all()
    counts: Counter[int] = Counter({int(skill_id): int(count) for skill_id, count in rows})
    for skill_id, entry in skill_invocation_buffer.pending_by_skill().items():
        counts[int(skill_id)] += int(entry["count"])
    return dict(counts)


def _refresh_published_stats(db: Session) -> None:
    skills = db.scalars(select(Skill).where(Skill.conversion_state == "published")).all()
    for skill in skills:
        skill_invocation_buffer.flush()
        stats = compute_direct_stats(db, skill.id, sample_size=100)
        skill.conversion_stats = stats
        tool = db.get(Tool, skill.published_tool_id) if skill.published_tool_id else None
        if tool is not None:
            tool.direct_stats = stats
    db.commit()


def run_cycle(trigger: str = "cron", skill_id: int | None = None) -> dict[str, Any]:
    """Run one conversion cycle. Returns a summary safe to expose over HTTP."""
    if not _cycle_lock.acquire(blocking=False):
        return {"status": "already_running", "message": "A conversion cycle is already running"}
    _set_running(True)
    try:
        with SessionLocal() as db:
            cfg = config_service.get_all(db)
            run = ConversionRun(trigger=trigger, status="running", detail={})
            db.add(run)
            db.commit()
            run_id = run.id

            if not is_llm_configured():
                run.status = "skipped"
                run.finished_at = _now()
                run.detail = {"reason": "LLM_API_KEY is not configured"}
                db.commit()
                result = run_dict(run)
                result["message"] = "LLM_API_KEY is not configured; conversion was skipped"
                return result

            created_after = _now() - timedelta(hours=CONVERSION_INTERVAL_HOURS)
            checked = converted = not_scriptable = published = errors = 0
            processed: list[dict[str, Any]] = []

            if skill_id is not None:
                skill = db.get(Skill, skill_id)
                if skill is None:
                    run.status = "failed"
                    run.finished_at = _now()
                    run.detail = {"error": f"Skill {skill_id} not found"}
                    db.commit()
                    return run_dict(run)
                if skill.conversion_state in {"published", "shadow"}:
                    run.finished_at = _now()
                    run.status = "completed"
                    run.detail = {
                        "processed": [
                            {"skill_id": skill.id, "name": skill.name, "result": "already_in_pipeline"}
                        ]
                    }
                    db.commit()
                    return run_dict(run)
                if skill.is_scriptable is False or skill.conversion_state == "not_scriptable":
                    run.finished_at = _now()
                    run.status = "completed"
                    run.detail = {
                        "processed": [
                            {"skill_id": skill.id, "name": skill.name, "result": "not_scriptable_locked"}
                        ]
                    }
                    db.commit()
                    return run_dict(run)
                candidates = [skill]
            else:
                usage = _hourly_usage(db, created_after)
                threshold = int(cfg["conversion.min_uses_per_hour"])
                eligible = [
                    (sid, count) for sid, count in usage.items() if count >= threshold
                ]
                eligible.sort(key=lambda pair: (-pair[1], pair[0]))
                skill_ids = [sid for sid, _ in eligible[: int(cfg["conversion.max_skills_per_cycle"])]]
                skills = {
                    item.id: item
                    for item in db.scalars(select(Skill).where(Skill.id.in_(skill_ids))).all()
                }
                candidates = []
                for sid, count in eligible:
                    skill = skills.get(sid)
                    if skill is None:
                        continue
                    if skill.conversion_state in {"idle", "failed"} and skill.is_scriptable is not False:
                        candidates.append(skill)
                    if len(candidates) >= int(cfg["conversion.max_skills_per_cycle"]):
                        break

            for skill in candidates:
                checked += 1
                try:
                    outcome = attempt_conversion(db, skill, cfg)
                except Exception as exc:  # attempt_conversion handles most; this is a safety net
                    logger.exception("Unexpected conversion failure for skill %s", skill.name)
                    db.rollback()
                    skill = db.get(Skill, skill.id)
                    if skill is not None:
                        skill.conversion_state = "failed"
                        skill.conversion_error = _last_error_message(exc)
                        add_event(db, skill.id, "conversion_error", {"error": _last_error_message(exc)[:500]})
                        db.commit()
                    outcome = "error"
                processed.append({"skill_id": skill.id, "name": skill.name, "result": outcome})
                if outcome in {"shadow", "published"}:
                    converted += 1
                    if outcome == "published":
                        published += 1
                elif outcome == "not_scriptable":
                    not_scriptable += 1
                elif outcome in {"error"}:
                    errors += 1

            _refresh_published_stats(db)
            run = db.get(ConversionRun, run_id)
            run.skills_checked = checked
            run.converted = converted
            run.not_scriptable = not_scriptable
            run.published = published
            run.errors = errors
            run.detail = {"processed": processed, "interval_hours": CONVERSION_INTERVAL_HOURS}
            run.status = "completed"
            run.finished_at = _now()
            db.commit()
            return run_dict(run)
    finally:
        _set_running(False)
        _cycle_lock.release()


def conversion_status(db: Session) -> dict[str, Any]:
    cfg = config_service.get_all(db)
    state_rows = db.execute(
        select(Skill.conversion_state, func.count(Skill.id)).group_by(Skill.conversion_state)
    ).all()
    states = {str(state): int(count) for state, count in state_rows}
    last_cron = db.scalar(
        select(ConversionRun)
        .where(ConversionRun.trigger == "cron")
        .order_by(ConversionRun.started_at.desc(), ConversionRun.id.desc())
        .limit(1)
    )
    last_run = db.scalar(
        select(ConversionRun).order_by(ConversionRun.started_at.desc(), ConversionRun.id.desc()).limit(1)
    )
    next_cron = None
    if last_cron and last_cron.started_at:
        next_cron = last_cron.started_at + timedelta(hours=CONVERSION_INTERVAL_HOURS)
    return {
        "llm_configured": is_llm_configured(),
        "llm_model": get_llm_service().model if is_llm_configured() else None,
        "running": is_cycle_running(),
        "interval_hours": CONVERSION_INTERVAL_HOURS,
        "min_uses_per_hour": int(cfg["conversion.min_uses_per_hour"]),
        "shadow_runs_required": int(cfg["conversion.shadow_runs_required"]),
        "generation_retries": int(cfg["conversion.generation_retries"]),
        "tool_audit_interval": int(cfg["conversion.tool_audit_interval"]),
        "cron_enabled": bool(cfg["conversion.cron_enabled"]),
        "states": states,
        "last_run": run_dict(last_run) if last_run else None,
        "last_cron_run": run_dict(last_cron) if last_cron else None,
        "next_cron_run_at": next_cron.isoformat() if next_cron else None,
        "pending_shadow": int(states.get("shadow", 0)),
    }
