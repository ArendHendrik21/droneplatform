"""Observation photos: upload rules and EXIF reading (alembic 0022;
docs/adr/0016-observation-photos.md)."""

import io
import math
import uuid
from dataclasses import dataclass
from datetime import datetime

from PIL import Image, UnidentifiedImageError
from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.models import Base, OrganizationOwnedMixin, TimestampMixin, UUIDPrimaryKeyMixin

MAX_PHOTO_BYTES = 20 * 1024 * 1024
MAX_PIXELS = 60_000_000  # refuse decompression bombs before decoding
ALLOWED = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}


class ObservationPhoto(UUIDPrimaryKeyMixin, TimestampMixin, OrganizationOwnedMixin, Base):
    __tablename__ = "observation_photos"

    observation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("observations.id", ondelete="RESTRICT"), nullable=False
    )
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(50), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256_checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    width_px: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height_px: Mapped[int | None] = mapped_column(Integer, nullable=True)
    taken_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False), nullable=True)
    exif_latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    exif_longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    distance_to_observation_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    caption: Mapped[str | None] = mapped_column(String(300), nullable=True)
    uploaded_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    withdrawn_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    withdrawn_reason: Mapped[str | None] = mapped_column(Text, nullable=True)


class PhotoUploadError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class PhotoFacts:
    mime_type: str
    width_px: int
    height_px: int
    taken_at: datetime | None
    latitude: float | None
    longitude: float | None


def _rational(value: object) -> float:
    try:
        return float(value)  # PIL IFDRational
    except (TypeError, ValueError, ZeroDivisionError):
        numerator, denominator = value  # type: ignore[misc]
        return numerator / denominator


def _gps(gps: dict) -> tuple[float, float] | None:
    # GPSLatitudeRef=1, GPSLatitude=2, GPSLongitudeRef=3, GPSLongitude=4
    try:
        lat_parts, lon_parts = gps[2], gps[4]
        lat = sum(_rational(p) / 60**i for i, p in enumerate(lat_parts))
        lon = sum(_rational(p) / 60**i for i, p in enumerate(lon_parts))
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return None
    if str(gps.get(1, "N")).upper().startswith("S"):
        lat = -lat
    if str(gps.get(3, "E")).upper().startswith("W"):
        lon = -lon
    if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0):
        return None
    return lat, lon


def read(content: bytes) -> PhotoFacts:
    if not content:
        raise PhotoUploadError("The file is empty")
    if len(content) > MAX_PHOTO_BYTES:
        raise PhotoUploadError("The photo is larger than 20 MB")
    try:
        with Image.open(io.BytesIO(content)) as image:
            if image.format not in ALLOWED:
                raise PhotoUploadError("Upload a JPEG, PNG or WebP photo")
            width, height = image.size
            if width * height > MAX_PIXELS:
                raise PhotoUploadError("The photo has too many pixels")
            exif = image.getexif()
            image.verify()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError) as exc:
        raise PhotoUploadError("The file is not a readable photo") from exc
    taken_at = None
    raw_time = exif.get_ifd(0x8769).get(36867) or exif.get(306)  # DateTimeOriginal, else DateTime
    if isinstance(raw_time, str):
        try:
            taken_at = datetime.strptime(raw_time.strip(), "%Y:%m:%d %H:%M:%S")
        except ValueError:
            taken_at = None
    position = _gps(dict(exif.get_ifd(0x8825)))
    return PhotoFacts(
        mime_type=ALLOWED[image.format],
        width_px=width,
        height_px=height,
        taken_at=taken_at,
        latitude=position[0] if position else None,
        longitude=position[1] if position else None,
    )


def distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in metres (haversine, mean Earth radius)."""
    r = 6_371_008.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))
