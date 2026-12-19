from __future__ import annotations

from functools import lru_cache

from app.config import settings
from app.storage.base import ObjectStorage
from app.storage.postgres import PostgresStorage
from app.storage.s3 import S3Storage


@lru_cache
def get_storage() -> ObjectStorage:
    if settings.s3_bucket:
        return S3Storage(settings)
    return PostgresStorage()


__all__ = ["ObjectStorage", "PostgresStorage", "S3Storage", "get_storage"]
