import enum
import uuid
from datetime import datetime

from geoalchemy2 import Geometry
from sqlalchemy import DateTime, ForeignKey, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.models import Base, OrganizationOwnedMixin, TimestampMixin, pg_enum


class ObservationOrigin(enum.StrEnum):
    SYSTEM_PROPOSED = "system_proposed"
    OPERATOR_MANUAL = "operator_manual"
    DERIVED_FROM_ANALYSIS = "derived_from_analysis"


class ObservationStatus(enum.StrEnum):
    PROPOSED = "proposed"
    ACCEPTED = "accepted"
    AMENDED = "amended"
    REJECTED = "rejected"


# Accepted and amended observations are signed findings: part of the
# dossier, and the only ones a customer may ever see (ARCHITECTURE.md §2.8).
SIGNED_FINDINGS = (ObservationStatus.ACCEPTED, ObservationStatus.AMENDED)


class ObservationCategory(enum.StrEnum):
    """What kind of thing was seen - a description of the observation, not
    a cause (PROJECT_SPEC.md §3a rule 2)."""

    CROP_CONDITION = "crop_condition"
    DAMAGE = "damage"
    WEEDS = "weeds"
    WATER = "water"
    OBSTACLE = "obstacle"
    OTHER = "other"


class ObservationSeverity(enum.StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class Observation(TimestampMixin, OrganizationOwnedMixin, Base):
    """A located finding on a property (PROJECT_SPEC.md §3a; ARCHITECTURE.md
    §7; docs/adr/0009-observations.md). The id may come from the device that
    recorded it (offline entry, idempotent resend), so it has no default
    here beyond the API's own."""

    __tablename__ = "observations"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    property_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("properties.id", ondelete="RESTRICT"), nullable=False
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    geometry: Mapped[object] = mapped_column(Geometry(geometry_type="GEOMETRY", srid=4326), nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    category: Mapped[ObservationCategory] = mapped_column(
        pg_enum(ObservationCategory, name="observation_category"), nullable=False
    )
    description: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[ObservationSeverity | None] = mapped_column(
        pg_enum(ObservationSeverity, name="observation_severity"), nullable=True
    )
    origin: Mapped[ObservationOrigin] = mapped_column(
        pg_enum(ObservationOrigin, name="observation_origin"), nullable=False
    )
    status: Mapped[ObservationStatus] = mapped_column(
        pg_enum(ObservationStatus, name="observation_status"), nullable=False
    )
    signed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    signed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    follow_up_flight_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("flights.id", ondelete="SET NULL"), nullable=True
    )
    follow_up_application_record_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("application_records.id", ondelete="SET NULL"), nullable=True
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
