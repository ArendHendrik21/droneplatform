import enum
import uuid

from sqlalchemy import BigInteger, ForeignKey, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.models import Base, OrganizationOwnedMixin, TimestampMixin, UUIDPrimaryKeyMixin, pg_enum


class SourceFormat(enum.StrEnum):
    DJI_KML = "dji_kml"
    DJI_KMZ = "dji_kmz"
    XAG_KML = "xag_kml"
    XAG_KMZ = "xag_kmz"
    # Enrichment format (ADR 0002) - a DJI SmartFarm/AGMS "Team Task Data
    # Report" export. No XAG counterpart exists in the research/fixtures this
    # was built from, so none is invented here (ARCHITECTURE.md §2.4).
    DJI_XLSX = "dji_xlsx"
    UNKNOWN = "unknown"


class FlightSourceFile(UUIDPrimaryKeyMixin, TimestampMixin, OrganizationOwnedMixin, Base):
    """Original, unmodified uploaded file (ARCHITECTURE.md §11, §2.3). Never
    overwritten by parsing; one-to-many ProcessingRuns reference it.
    """

    __tablename__ = "flight_source_files"

    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    uploader_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )

    original_filename: Mapped[str] = mapped_column(String(500), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(200), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256_checksum: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    storage_key: Mapped[str] = mapped_column(String(1000), nullable=False, unique=True)

    source_format: Mapped[SourceFormat] = mapped_column(
        pg_enum(SourceFormat, name="source_format"),
        nullable=False,
        default=SourceFormat.UNKNOWN,
        server_default=SourceFormat.UNKNOWN.value,
    )

    # FLIGHT_DATA_SPEC.md §18: force re-upload creates a new row pointing back
    # at the file it duplicates, instead of silently masking the relationship.
    duplicate_of_file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("flight_source_files.id", ondelete="SET NULL"), nullable=True
    )
