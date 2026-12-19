from __future__ import annotations

import logging
from typing import Any

from app.config import Settings
from app.storage.base import ObjectStorage

logger = logging.getLogger(__name__)


class S3Storage(ObjectStorage):
    """S3-compatible object storage. Used when S3_BUCKET is configured."""

    backend_name = "s3"

    def __init__(self, cfg: Settings) -> None:
        import boto3
        from botocore.config import Config

        self.bucket = cfg.s3_bucket
        self.prefix = cfg.s3_prefix or ""
        kwargs: dict[str, Any] = {
            "region_name": cfg.s3_region,
            "config": Config(signature_version="s3v4", retries={"max_attempts": 3, "mode": "standard"}),
        }
        if cfg.s3_endpoint_url:
            kwargs["endpoint_url"] = cfg.s3_endpoint_url
        if cfg.s3_access_key_id and cfg.s3_secret_access_key:
            kwargs["aws_access_key_id"] = cfg.s3_access_key_id
            kwargs["aws_secret_access_key"] = cfg.s3_secret_access_key
        self.client = boto3.client("s3", **kwargs)

    def _full_key(self, key: str) -> str:
        return f"{self.prefix}{key}"

    def put_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        self.client.put_object(
            Bucket=self.bucket,
            Key=self._full_key(key),
            Body=data,
            ContentType=content_type,
        )
        return key

    def get_bytes(self, key: str) -> bytes:
        try:
            response = self.client.get_object(Bucket=self.bucket, Key=self._full_key(key))
        except self.client.exceptions.NoSuchKey as exc:
            raise FileNotFoundError(key) from exc
        return response["Body"].read()

    def exists(self, key: str) -> bool:
        try:
            self.client.head_object(Bucket=self.bucket, Key=self._full_key(key))
            return True
        except Exception as exc:  # botocore ClientError for 404
            code = getattr(exc, "response", {}).get("Error", {}).get("Code", "")
            if code in {"404", "NoSuchKey", "NotFound"}:
                return False
            raise

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=self._full_key(key))
