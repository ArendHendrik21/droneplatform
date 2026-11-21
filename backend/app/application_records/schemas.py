import re
import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.application_records.models import DoseUnit, QuantityUnit, TypeOfUse
from app.flights.normalization.models import DerivationType

# BBCH growth stages are two-digit codes (00-99); a range such as "61-65" is
# how labels and advisers often state a window. Anything else is rejected
# rather than stored as free text that cannot be checked later.
_BBCH_PATTERN = re.compile(r"^\d{2}(-\d{2})?$")
# EPPO codes are short uppercase alphanumeric identifiers (e.g. TRZAW,
# SOLTU, 1VITG). Kept permissive on length, strict on characters.
_EPPO_PATTERN = re.compile(r"^[0-9A-Z]{4,10}$")


class _RecordValues(BaseModel):
    """The editable value fields, shared by create and update. All optional:
    an Application record is filled in progressively (PROJECT_SPEC.md §23),
    and a missing field is reported as missing, never defaulted."""

    product_name: str | None = Field(default=None, max_length=200)
    authorisation_number: str | None = Field(default=None, max_length=50)
    application_date: date | None = None
    started_at: datetime | None = None
    dose_value: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=4)
    dose_unit: DoseUnit | None = None
    parcel_reference: str | None = Field(default=None, max_length=200)
    area_treated_m2: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=3)
    crop_name: str | None = Field(default=None, max_length=200)
    crop_eppo_code: str | None = Field(default=None, max_length=10)
    growth_stage_bbch: str | None = Field(default=None, max_length=20)
    applicator_name: str | None = Field(default=None, max_length=200)
    equipment: str | None = Field(default=None, max_length=300)
    quantity_applied_value: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=3)
    quantity_applied_unit: QuantityUnit | None = None

    @field_validator(
        "product_name",
        "authorisation_number",
        "parcel_reference",
        "crop_name",
        "crop_eppo_code",
        "growth_stage_bbch",
        "applicator_name",
        "equipment",
        mode="before",
    )
    @classmethod
    def _blank_is_none(cls, value: object) -> object:
        # An empty form field means "not filled in", which is stored as NULL -
        # never as an empty string that would read as a real value.
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value

    @field_validator("crop_eppo_code")
    @classmethod
    def _check_eppo(cls, value: str | None) -> str | None:
        if value is None:
            return None
        upper = value.upper()
        if not _EPPO_PATTERN.match(upper):
            raise ValueError("EPPO code must be 4-10 letters/digits, e.g. TRZAW")
        return upper

    @field_validator("growth_stage_bbch")
    @classmethod
    def _check_bbch(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not _BBCH_PATTERN.match(value):
            raise ValueError("BBCH stage must be two digits (e.g. 31) or a range (e.g. 61-65)")
        return value

    @field_validator("started_at")
    @classmethod
    def _require_timezone(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("started_at must include a time zone offset")
        return value


class ApplicationRecordCreateRequest(_RecordValues):
    type_of_use: TypeOfUse = TypeOfUse.SURFACE_AREA
    # When true, fields the job's application flights can supply are filled
    # first (date, start time, area, quantity, equipment, product/dose when
    # the flights agree), then any explicit values in this request override
    # them. See app.application_records.prefill.
    prefill_from_flights: bool = False


class ApplicationRecordUpdateRequest(_RecordValues):
    """PATCH-style: only fields present in the request body change (same
    convention as JobUpdateRequest). Sending null clears a field."""


class ApplicationRecordVoidRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=1000)


class FieldProvenanceResponse(BaseModel):
    """The newest canonical provenance row for one field of the record."""

    model_config = ConfigDict(from_attributes=True)

    field_name: str
    derivation_type: DerivationType
    source_format: str | None
    source_field: str | None
    source_value: str | None
    source_unit: str | None
    normalized_value: str | None
    normalized_unit: str | None
    calculation_method: str | None
    calculation_version: int | None
    created_at: datetime


class ApplicationRecordResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    job_id: uuid.UUID
    type_of_use: TypeOfUse

    product_name: str | None
    authorisation_number: str | None
    application_date: date | None
    started_at: datetime | None
    # IANA zone application_date and the local start hour are in.
    time_zone: str
    dose_value: float | None
    dose_unit: DoseUnit | None
    parcel_reference: str | None
    area_treated_m2: float | None
    crop_name: str | None
    crop_eppo_code: str | None
    growth_stage_bbch: str | None
    applicator_name: str | None
    equipment: str | None
    quantity_applied_value: float | None
    quantity_applied_unit: QuantityUnit | None

    created_by_user_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime
    voided_at: datetime | None
    void_reason: str | None

    # Annex A items still empty. Completeness only - never a statement that
    # the record or the operation is legally compliant (ADR 0005 §7).
    missing_fields: list[str]
    # Items required only "where relevant" - when the product label states
    # them (start time, BBCH stage) - that are empty: the operator checks the
    # label, the system does not decide.
    check_label_fields: list[str]
    provenance: dict[str, FieldProvenanceResponse]
    # Notes from prefill about values the flights could not supply (e.g.
    # "area missing on 1 of 2 flights"). Only populated on the create
    # response that ran the prefill.
    prefill_notes: list[str] = []
