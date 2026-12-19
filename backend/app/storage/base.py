from __future__ import annotations

from abc import ABC, abstractmethod


class ObjectStorage(ABC):
    """Interface shared by PostgreSQL BYTEA and S3 storage backends."""

    backend_name: str = "unknown"

    @abstractmethod
    def put_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        """Store bytes under ``key`` and return the stored key."""

    @abstractmethod
    def get_bytes(self, key: str) -> bytes:
        """Read bytes for ``key``. Raise ``FileNotFoundError`` when missing."""

    @abstractmethod
    def exists(self, key: str) -> bool:
        """Return True when an object exists under ``key``."""

    @abstractmethod
    def delete(self, key: str) -> None:
        """Delete the object if it exists."""
