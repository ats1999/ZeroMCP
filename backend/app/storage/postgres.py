from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select

from app.database import SessionLocal
from app.models import StoredObject
from app.storage.base import ObjectStorage


class PostgresStorage(ObjectStorage):
    backend_name = "postgres"

    def put_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        with SessionLocal() as db:
            row = db.get(StoredObject, key)
            if row is None:
                row = StoredObject(key=key, data=data, content_type=content_type, size=len(data))
                db.add(row)
            else:
                row.data = data
                row.content_type = content_type
                row.size = len(data)
                row.created_at = datetime.now(timezone.utc)
            db.commit()
        return key

    def get_bytes(self, key: str) -> bytes:
        with SessionLocal() as db:
            row = db.get(StoredObject, key)
            if row is None:
                raise FileNotFoundError(key)
            return bytes(row.data)

    def exists(self, key: str) -> bool:
        with SessionLocal() as db:
            return db.scalar(select(StoredObject.key).where(StoredObject.key == key)) is not None

    def delete(self, key: str) -> None:
        with SessionLocal() as db:
            row = db.get(StoredObject, key)
            if row is not None:
                db.delete(row)
                db.commit()
