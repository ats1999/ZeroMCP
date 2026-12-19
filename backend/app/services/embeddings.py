"""Embedding provider and text chunking.

Two providers are supported:
* ``hash``   - local, deterministic feature-hashing embeddings (no network/key).
* ``openai`` - any OpenAI-compatible ``/embeddings`` endpoint.

The vector column uses a fixed dimension chosen by EMBEDDING_DIMENSION at
bootstrap. Re-registration embeds chunks with the same provider.
"""
from __future__ import annotations

import hashlib
import logging
import math
import re
import time
from collections import Counter

import httpx
from sqlalchemy.orm import Session

from app.config import settings

logger = logging.getLogger(__name__)

_WORD_RE = re.compile(r"[a-z0-9]+")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


class EmbeddingError(RuntimeError):
    pass


def _normalize(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vector))
    if norm == 0:
        return vector
    return [v / norm for v in vector]


def _hash_embed_one(text: str, dim: int) -> list[float]:
    """Signed feature hashing over words and character trigrams."""
    vector = [0.0] * dim
    words = _WORD_RE.findall(text.lower())
    counts = Counter(words)
    for word, tf in counts.items():
        weight = 1.0 + math.log(tf)
        features = [f"w:{word}"]
        padded = f"<{word}>"
        if len(padded) >= 3:
            features.extend(f"c:{padded[i:i + 3]}" for i in range(len(padded) - 2))
        for feature in features:
            digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
            index = int.from_bytes(digest[:4], "big") % dim
            sign = 1.0 if digest[4] & 1 else -1.0
            feature_weight = weight if feature.startswith("w:") else 0.35 * weight
            vector[index] += sign * feature_weight
    return _normalize(vector)


class EmbeddingService:
    def __init__(self) -> None:
        self.provider = settings.embedding_provider
        self.dim = settings.embedding_dimension
        self.model = settings.embedding_model if self.provider != "hash" else "hash-blake2b-384"
        if self.provider not in {"hash", "openai"}:
            raise EmbeddingError(
                f"Unsupported EMBEDDING_PROVIDER={self.provider!r}; use 'hash' or 'openai'"
            )
        if self.provider == "hash" and self.dim != 384:
            # The hashing scheme is dimension-agnostic, so custom dimensions are valid.
            self.model = f"hash-blake2b-{self.dim}"

    @property
    def is_local(self) -> bool:
        return self.provider == "hash"

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        if self.provider == "hash":
            return [_hash_embed_one(text, self.dim) for text in texts]
        return self._embed_openai(texts)

    def embed_query(self, text: str) -> list[float]:
        return self.embed_texts([text])[0]

    def _embed_openai(self, texts: list[str]) -> list[list[float]]:
        api_key = settings.embedding_api_key or settings.llm_api_key
        if not api_key:
            raise EmbeddingError("EMBEDDING_PROVIDER=openai needs EMBEDDING_API_KEY or LLM_API_KEY")
        base_url = settings.embedding_base_url or settings.llm_base_url
        url = f"{base_url.rstrip('/')}/embeddings"
        payload: dict[str, object] = {"model": self.model, "input": texts}
        if self.dim != 384 or "text-embedding-3" in self.model:
            payload["dimensions"] = self.dim
        started = time.perf_counter()
        error: str | None = None
        tokens_in = 0
        try:
            with httpx.Client(timeout=settings.llm_timeout_seconds) as client:
                response = client.post(
                    url,
                    headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                    json=payload,
                )
                response.raise_for_status()
                data = response.json()
            tokens_in = int((data.get("usage") or {}).get("prompt_tokens") or 0)
            items = sorted(data.get("data", []), key=lambda item: item.get("index", 0))
            vectors = [[float(x) for x in item["embedding"]] for item in items]
            if len(vectors) != len(texts):
                raise EmbeddingError("Embedding provider returned an unexpected number of vectors")
            if any(len(vector) != self.dim for vector in vectors):
                raise EmbeddingError(
                    f"Embedding dimension mismatch: expected {self.dim}; "
                    "set EMBEDDING_DIMENSION to match the model"
                )
            return vectors
        except Exception as exc:
            error = str(exc)[:500]
            raise EmbeddingError(f"Embedding request failed: {exc}") from exc
        finally:
            from app.services.llm_service import record_llm_call

            record_llm_call(
                provider="openai_compatible",
                model=self.model,
                purpose="embedding",
                tokens_in=tokens_in,
                tokens_out=0,
                duration_ms=int((time.perf_counter() - started) * 1000),
                success=error is None,
                error=error,
            )


def chunk_text(text: str, chunk_size: int = 1200, overlap: int = 200) -> list[str]:
    """Split markdown/plain text into overlapping chunks, preferring headings,
    blank lines and sentence boundaries. Always makes progress."""
    text = text.replace("\r\n", "\n").strip()
    if not text:
        return []
    chunk_size = max(100, chunk_size)
    overlap = max(0, min(overlap, chunk_size // 2))
    if len(text) <= chunk_size:
        return [text]

    # Build atomic units: paragraphs, then sentences for very long paragraphs.
    units: list[str] = []
    for paragraph in re.split(r"\n\s*\n", text):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        if len(paragraph) <= chunk_size:
            units.append(paragraph)
            continue
        for sentence in _SENTENCE_SPLIT_RE.split(paragraph):
            sentence = sentence.strip()
            if len(sentence) <= chunk_size:
                units.append(sentence)
            else:
                for start in range(0, len(sentence), chunk_size):
                    units.append(sentence[start : start + chunk_size])

    chunks: list[str] = []
    current: list[str] = []
    current_len = 0

    def emit() -> None:
        nonlocal current, current_len
        if current:
            chunks.append("\n\n".join(current).strip())
            current, current_len = [], 0

    for unit in units:
        addition = len(unit) + (2 if current else 0)
        if current and current_len + addition > chunk_size:
            emit()
            # Start the next chunk with a suffix of the previous chunk for continuity.
            if overlap > 0 and chunks:
                tail = chunks[-1][-overlap:].strip()
                if tail:
                    current = [tail]
                    current_len = len(tail)
        current.append(unit)
        current_len += len(unit) + (2 if len(current) > 1 else 0)
    emit()
    return chunks


def skill_chunks_for(
    name: str,
    description: str,
    tags: list[str],
    content: str,
    files: dict[str, str] | None,
    chunk_size: int,
    overlap: int,
) -> list[str]:
    """Create searchable chunks: metadata + instructions, then supporting files."""
    header = (
        f"Skill: {name}\nDescription: {description}\n"
        f"Tags: {', '.join(tags) if tags else 'none'}"
    )
    body_parts = [header, content]
    if files:
        for path in sorted(files):
            file_content = files[path]
            if not file_content.strip() or len(file_content) > 200_000:
                continue
            body_parts.append(f"## File: {path}\n{file_content}")
    pieces = chunk_text("\n\n".join(body_parts), chunk_size, overlap)
    return pieces or [header]


_embedding_service: EmbeddingService | None = None


def get_embedding_service() -> EmbeddingService:
    global _embedding_service
    if _embedding_service is None:
        _embedding_service = EmbeddingService()
    return _embedding_service
