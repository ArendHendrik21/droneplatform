"""Secure upload handling (SECURITY.md §8; FLIGHT_DATA_SPEC.md §3, §18).
Never trusts a filename extension or client-supplied MIME type alone.
"""

import hashlib
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.flights.ingestion.models import FlightSourceFile

MAX_UPLOAD_SIZE_BYTES = 200 * 1024 * 1024
ALLOWED_EXTENSIONS = (".kml", ".kmz", ".xlsx")
_KML_MAGIC_PREFIXES = (b"<?xml", b"<kml")
# XLSX is also a ZIP container and is not distinguishable from KMZ by its
# first bytes alone - both start with the same local-file-header signature.
# Routing between the two untrusted-ZIP formats is by extension; this magic
# check is defense-in-depth confirming the body really is a ZIP, not proof of
# which ZIP-based format it is (ADR 0002 decision 4).
_ZIP_MAGIC_PREFIXES = (b"PK\x03\x04", b"PK\x05\x06")


class UploadValidationError(Exception):
    pass


def validate_upload(*, filename: str, size_bytes: int, content_head: bytes) -> None:
    if size_bytes > MAX_UPLOAD_SIZE_BYTES:
        raise UploadValidationError(f"File exceeds maximum upload size ({MAX_UPLOAD_SIZE_BYTES} bytes)")
    if size_bytes == 0:
        raise UploadValidationError("File is empty")

    lowered = filename.lower()
    if not lowered.endswith(ALLOWED_EXTENSIONS):
        raise UploadValidationError(f"Unsupported file extension: {filename!r} (expected .kml or .kmz)")

    # Content sniff, independent of the claimed extension/MIME type.
    stripped = content_head.lstrip()
    looks_like_kml = any(stripped.startswith(prefix) for prefix in _KML_MAGIC_PREFIXES)
    looks_like_zip = content_head[:4] in _ZIP_MAGIC_PREFIXES

    if lowered.endswith(".xlsx"):
        if not looks_like_zip:
            raise UploadValidationError(
                "File content does not match an XLSX (ZIP) signature - refusing to trust the extension alone"
            )
        return

    if not (looks_like_kml or looks_like_zip):
        raise UploadValidationError(
            "File content does not match a KML or KMZ signature - refusing to trust the extension alone"
        )


def compute_sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


async def find_same_job_duplicate(
    session: AsyncSession, *, job_id: uuid.UUID, checksum: str
) -> FlightSourceFile | None:
    result = await session.execute(
        select(FlightSourceFile).where(
            FlightSourceFile.job_id == job_id, FlightSourceFile.sha256_checksum == checksum
        )
    )
    return result.scalars().first()


async def find_cross_job_duplicates(
    session: AsyncSession, *, job_id: uuid.UUID, checksum: str
) -> list[FlightSourceFile]:
    result = await session.execute(
        select(FlightSourceFile).where(
            FlightSourceFile.job_id != job_id, FlightSourceFile.sha256_checksum == checksum
        )
    )
    return list(result.scalars().all())


def guess_content_type(filename: str) -> str:
    lowered = filename.lower()
    if lowered.endswith(".kmz"):
        return "application/vnd.google-earth.kmz"
    if lowered.endswith(".xlsx"):
        return "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return "application/vnd.google-earth.kml+xml"
