"""Object storage abstraction (ARCHITECTURE.md §11).

Backed by an S3-compatible client (boto3) throughout: MinIO in local development,
Supabase Storage (S3-compatible API) or AWS S3 in production. Business code never
talks to a storage vendor SDK directly - only through this interface.
"""

import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import BinaryIO

import boto3
from botocore.client import Config as BotoConfig

from app.config.settings import get_settings


@dataclass(frozen=True, slots=True)
class StoredObjectMetadata:
    key: str
    size_bytes: int
    content_type: str


class StorageService:
    def __init__(self) -> None:
        settings = get_settings()
        self._bucket = settings.storage_bucket
        self._client = boto3.client(
            "s3",
            endpoint_url=settings.storage_endpoint_url,
            aws_access_key_id=settings.storage_access_key_id,
            aws_secret_access_key=settings.storage_secret_access_key,
            region_name=settings.storage_region,
            config=BotoConfig(
                signature_version="s3v4",
                s3={"addressing_style": "path" if settings.storage_use_path_style else "auto"},
            ),
        )

    def _ensure_bucket(self) -> None:
        try:
            self._client.head_bucket(Bucket=self._bucket)
        except Exception:
            self._client.create_bucket(Bucket=self._bucket)

    def generate_storage_key(self, *, organization_id: uuid.UUID, category: str, filename: str) -> str:
        # Random component prevents filename-guessing/enumeration (SECURITY.md §8).
        safe_suffix = uuid.uuid4().hex
        return f"{organization_id}/{category}/{safe_suffix}-{filename}"

    def upload(self, *, key: str, fileobj: BinaryIO, content_type: str) -> StoredObjectMetadata:
        self._ensure_bucket()
        fileobj.seek(0, 2)
        size_bytes = fileobj.tell()
        fileobj.seek(0)
        self._client.upload_fileobj(
            fileobj, self._bucket, key, ExtraArgs={"ContentType": content_type}
        )
        return StoredObjectMetadata(key=key, size_bytes=size_bytes, content_type=content_type)

    def download(self, *, key: str) -> bytes:
        response = self._client.get_object(Bucket=self._bucket, Key=key)
        return response["Body"].read()

    def delete(self, *, key: str) -> None:
        self._client.delete_object(Bucket=self._bucket, Key=key)

    def create_signed_url(self, *, key: str, expires_in: timedelta = timedelta(minutes=10)) -> str:
        return self._client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self._bucket, "Key": key},
            ExpiresIn=int(expires_in.total_seconds()),
        )

    def get_metadata(self, *, key: str) -> StoredObjectMetadata:
        head = self._client.head_object(Bucket=self._bucket, Key=key)
        return StoredObjectMetadata(
            key=key,
            size_bytes=head["ContentLength"],
            content_type=head.get("ContentType", "application/octet-stream"),
        )
