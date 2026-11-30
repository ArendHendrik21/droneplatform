import enum
import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Numeric, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.organizations.time_zone import DEFAULT_TIME_ZONE
from app.shared.models import Base, OrganizationOwnedMixin, TimestampMixin, UUIDPrimaryKeyMixin, pg_enum


class TypeOfUse(enum.StrEnum):
    """The three use types of the Annex to Implementing Regulation (EU)
    2023/564, each with its own field list. Only SURFACE_AREA (Annex part A:
    fields, amenity areas, non-crop areas, non-permanent greenhouses) is
    modelled today - drone work is always part A. The other two values exist
    so the column never has to change; the API rejects them until their
    field lists are modelled (docs/adr/0005-application-record.md §2).
    """

    SURFACE_AREA = "surface_area"
    CLOSED_SPACE = "closed_space"
    SEED_TREATMENT = "seed_treatment"


class DoseUnit(enum.StrEnum):
    """Annex A item 3: "amount of product applied per hectare, in kilograms
    or litres". Stored with its explicit unit (FLIGHT_DATA_SPEC.md §9:
    "dosage: explicit unit rather than a bare number")."""

    LITRES_PER_HECTARE = "L/ha"
    KILOGRAMS_PER_HECTARE = "kg/ha"


class QuantityUnit(enum.StrEnum):
    LITRES = "L"
    KILOGRAMS = "kg"


# Field names that carry per-field provenance (the regulation's Annex A items
# plus the additional fields PROJECT_SPEC.md §13a asks for). type_of_use is
# not in this list: it is a classification chosen at creation, not a value
# that can come from flight data.
RECORD_VALUE_FIELDS: tuple[str, ...] = (
    "product_name",
    "authorisation_number",
    "application_date",
    "started_at",
    "dose_value",
    "dose_unit",
    "parcel_reference",
    "area_treated_m2",
    "crop_name",
    "crop_eppo_code",
    "growth_stage_bbch",
    "applicator_name",
    "equipment",
    "quantity_applied_value",
    "quantity_applied_unit",
)


class ApplicationRecord(UUIDPrimaryKeyMixin, TimestampMixin, OrganizationOwnedMixin, Base):
    """One use of one plant protection product within a Job - the treatment
    record PROJECT_SPEC.md §13a describes (docs/adr/0005-application-record.md).

    Every value column is nullable: the record is filled in progressively,
    partly from the job's flights and partly by the operator, and an empty
    field is shown as missing, never as zero (ARCHITECTURE.md §2.4). Each
    value's origin lives in the canonical provenance table
    (FlightValueProvenance rows with application_record_id set).

    Never deleted: a mistaken record is voided (voided_at/void_reason) and
    stays visible in the job, but is left out of the customer copy.
    """

    __tablename__ = "application_records"

    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    type_of_use: Mapped[TypeOfUse] = mapped_column(
        pg_enum(TypeOfUse, name="application_type_of_use"), nullable=False
    )

    # --- Annex A item 1 ---
    product_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    authorisation_number: Mapped[str | None] = mapped_column(String(50), nullable=True)

    # --- Annex A item 2: date (local) and, where relevant, start time ---
    application_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # The IANA zone application_date and the local start hour were derived
    # in: the organization's zone when the record was created (alembic
    # 0011). Kept per record so a later change of the organization's zone
    # never reinterprets an existing record.
    time_zone: Mapped[str] = mapped_column(
        String(64), nullable=False, default=DEFAULT_TIME_ZONE, server_default=DEFAULT_TIME_ZONE
    )

    # --- Annex A item 3 ---
    dose_value: Mapped[float | None] = mapped_column(Numeric(12, 4), nullable=True)
    dose_unit: Mapped[DoseUnit | None] = mapped_column(
        pg_enum(DoseUnit, name="application_dose_unit"), nullable=True
    )

    # --- Annex A item 4: IACS land unit, or the Member State's alternative ---
    parcel_reference: Mapped[str | None] = mapped_column(String(200), nullable=True)

    # --- Annex A item 5: stored in canonical m², hectares at presentation ---
    area_treated_m2: Mapped[float | None] = mapped_column(Numeric(14, 3), nullable=True)

    # --- Annex A item 6 ---
    crop_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    crop_eppo_code: Mapped[str | None] = mapped_column(String(10), nullable=True)
    growth_stage_bbch: Mapped[str | None] = mapped_column(String(20), nullable=True)

    # --- beyond the regulation (PROJECT_SPEC.md §13a) ---
    # Personal data: internal only, never in the customer copy (ADR 0005 §5).
    applicator_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    equipment: Mapped[str | None] = mapped_column(String(300), nullable=True)
    quantity_applied_value: Mapped[float | None] = mapped_column(Numeric(14, 3), nullable=True)
    quantity_applied_unit: Mapped[QuantityUnit | None] = mapped_column(
        pg_enum(QuantityUnit, name="application_quantity_unit"), nullable=True
    )

    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    # --- voiding (ADR 0005 §4) ---
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    voided_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    void_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
