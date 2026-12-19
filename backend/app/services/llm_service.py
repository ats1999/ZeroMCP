"""OpenAI-compatible chat client with call/token accounting.

Every LLM request is written to ``llm_calls`` with input/output token counts,
purpose, duration and success flag. If no API key is configured, calls raise
``LLMNotConfigured`` and nothing is recorded.
"""
from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass
from typing import Any

import httpx

from app.config import settings
from app.database import SessionLocal
from app.models import LlmCall

logger = logging.getLogger(__name__)


class LLMNotConfigured(RuntimeError):
    pass


class LLMError(RuntimeError):
    def __init__(self, message: str, tokens_in: int = 0, tokens_out: int = 0) -> None:
        super().__init__(message)
        self.tokens_in = tokens_in
        self.tokens_out = tokens_out


@dataclass
class LLMResult:
    text: str
    tokens_in: int
    tokens_out: int
    model: str


def is_llm_configured() -> bool:
    return bool(settings.llm_api_key)


def record_llm_call(
    *,
    provider: str,
    model: str,
    purpose: str,
    tokens_in: int,
    tokens_out: int,
    duration_ms: int,
    success: bool,
    error: str | None = None,
    skill_id: int | None = None,
    tool_id: int | None = None,
) -> None:
    try:
        with SessionLocal() as db:
            db.add(
                LlmCall(
                    provider=provider,
                    model=model,
                    purpose=purpose,
                    skill_id=skill_id,
                    tool_id=tool_id,
                    tokens_in=max(0, int(tokens_in)),
                    tokens_out=max(0, int(tokens_out)),
                    duration_ms=max(0, int(duration_ms)),
                    success=success,
                    error=error[:1000] if error else None,
                )
            )
            db.commit()
    except Exception:  # accounting must never break the main flow
        logger.exception("Failed to record LLM call metric")


def _extract_json(text: str) -> Any:
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass
    decoder = json.JSONDecoder()
    for index, char in enumerate(cleaned):
        if char in "{[":
            try:
                value, _ = decoder.raw_decode(cleaned[index:])
                return value
            except json.JSONDecodeError:
                continue
    raise ValueError("Response did not contain valid JSON")


class LLMService:
    provider = "openai_compatible"

    def __init__(self) -> None:
        self.api_key = settings.llm_api_key
        self.base_url = settings.llm_base_url.rstrip("/")
        self.model = settings.llm_model
        self.timeout = settings.llm_timeout_seconds

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        purpose: str,
        skill_id: int | None = None,
        tool_id: int | None = None,
        json_mode: bool = False,
        temperature: float = 0.1,
        max_tokens: int | None = None,
    ) -> LLMResult:
        if not self.api_key:
            raise LLMNotConfigured(
                "LLM_API_KEY is not configured. Set it to enable autonomous skill conversion."
            )
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
        }
        if max_tokens:
            payload["max_tokens"] = max_tokens
        started = time.perf_counter()
        tokens_in = 0
        tokens_out = 0
        error: str | None = None
        try:
            with httpx.Client(timeout=self.timeout) as client:
                for attempt in range(2):
                    body = dict(payload)
                    if json_mode:
                        body["response_format"] = {"type": "json_object"}
                    response = client.post(
                        f"{self.base_url}/chat/completions",
                        headers={
                            "Authorization": f"Bearer {self.api_key}",
                            "Content-Type": "application/json",
                        },
                        json=body,
                    )
                    # Some OpenAI-compatible servers reject response_format. Retry without it once.
                    if response.status_code in {400, 422} and json_mode and attempt == 0:
                        if "response_format" in response.text or "json" in response.text.lower():
                            json_mode = False
                            continue
                    response.raise_for_status()
                    data = response.json()
                    usage = data.get("usage") or {}
                    tokens_in = int(usage.get("prompt_tokens") or 0)
                    tokens_out = int(usage.get("completion_tokens") or 0)
                    choices = data.get("choices") or []
                    if not choices:
                        raise LLMError("LLM response has no choices")
                    text = choices[0].get("message", {}).get("content") or ""
                    return LLMResult(
                        text=text,
                        tokens_in=tokens_in,
                        tokens_out=tokens_out,
                        model=data.get("model") or self.model,
                    )
            raise LLMError("LLM request failed")
        except LLMError as exc:
            error = str(exc)
            raise
        except httpx.HTTPStatusError as exc:
            error = f"HTTP {exc.response.status_code}: {exc.response.text[:400]}"
            raise LLMError(error, tokens_in, tokens_out) from exc
        except Exception as exc:
            error = str(exc)[:500]
            raise LLMError(error, tokens_in, tokens_out) from exc
        finally:
            record_llm_call(
                provider=self.provider,
                model=self.model,
                purpose=purpose,
                tokens_in=tokens_in,
                tokens_out=tokens_out,
                duration_ms=int((time.perf_counter() - started) * 1000),
                success=error is None,
                error=error,
                skill_id=skill_id,
                tool_id=tool_id,
            )

    def chat_json(
        self,
        messages: list[dict[str, str]],
        *,
        purpose: str,
        skill_id: int | None = None,
        tool_id: int | None = None,
        temperature: float = 0.1,
    ) -> tuple[Any, LLMResult]:
        result = self.chat(
            messages,
            purpose=purpose,
            skill_id=skill_id,
            tool_id=tool_id,
            json_mode=True,
            temperature=temperature,
        )
        try:
            return _extract_json(result.text), result
        except ValueError as exc:
            raise LLMError(f"LLM did not return valid JSON: {result.text[:300]}", result.tokens_in, result.tokens_out) from exc


_llm_service: LLMService | None = None


def get_llm_service() -> LLMService:
    global _llm_service
    if _llm_service is None:
        _llm_service = LLMService()
    return _llm_service
