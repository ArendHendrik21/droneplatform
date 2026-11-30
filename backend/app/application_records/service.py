"""Application record domain logic (PROJECT_SPEC.md §13a;
docs/adr/0005-application-record.md). Called from app/api/v1/
application_records.py; every function takes the caller's RLS-scoped session,
so tenant isolation is the database's job as well as the API's.
"""

import csv
import io
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application_records.models import (
    RECORD_VALUE_FIELDS,
    ApplicationRecord,
    DoseUnit,
    QuantityUnit,
    TypeOfUse,
)
from app.application_records.prefill import (
    RECORD_TIME_ZONE,
    FlightFacts,
    ParcelAreaFacts,
    PrefillResult,
    ProvenanceDraft,
)
from app.application_records.schemas import ApplicationRecordResponse, FieldProvenanceResponse
from app.flights.normalization.models import (
    DerivationType,
    Flight,
    FlightSourceLink,
    FlightSourceRole,
    FlightType,
    FlightValueProvenance,
)
from app.jobs.models import Job
from app.jobs.parcel_coverage import compute_job_parcel_coverage

# Annex A of Implementing Regulation (EU) 2023/564 (treatment of surface
# areas). Each entry: the item, and the record fields that must be filled
# for it. Only completeness is checked - never legality (ADR 0005 §7).
REQUIRED_FIELDS_SURFACE_AREA: tuple[str, ...] = (
    "product_name",
    "authorisation_number",
    "application_date",
    "dose_value",
    "dose_unit",
    "parcel_reference",
    "area_treated_m2",
    "crop_name",
)
# Required only "where relevant": start time and growth stage. Whether they
# are relevant depends on the product label, which the system does not read.
CHECK_LABEL_FIELDS_SURFACE_AREA: tuple[str, ...] = ("started_at", "growth_stage_bbch")

_USER_INPUT_FORMAT = "user_input"

_NORMALIZED_UNITS: dict[str, str] = {
    "area_treated_m2": "m2",
}


class UnsupportedTypeOfUseError(ValueError):
    """Annex parts B and C are not modelled yet (ADR 0005 §2)."""


def ensure_supported_type(type_of_use: TypeOfUse) -> None:
    if type_of_use is not TypeOfUse.SURFACE_AREA:
        raise UnsupportedTypeOfUseError(
            "Only treatment of surface areas (Annex part A of Regulation (EU) 2023/564) is supported; "
            "closed spaces and seed treatment are not modelled yet"
        )


def _normalized(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, DoseUnit | QuantityUnit):
        return value.value
    return str(value)


def _same_value(current: object, new: object) -> bool:
    """Numeric columns come back from the database as Decimal with the
    column's scale ("12.5000"); compare numbers as numbers so re-sending an
    unchanged value is not recorded as a change."""
    if current is None or new is None:
        return current is None and new is None
    if isinstance(current, Decimal | int | float) and isinstance(new, Decimal | int | float):
        return Decimal(str(current)) == Decimal(str(new))
    return _normalized(current) == _normalized(new)


def _normalized_unit(field_name: str, record: ApplicationRecord) -> str | None:
    if field_name in _NORMALIZED_UNITS:
        return _NORMALIZED_UNITS[field_name]
    if field_name == "dose_value" and record.dose_unit is not None:
        return record.dose_unit.value
    if field_name == "quantity_applied_value" and record.quantity_applied_unit is not None:
        return record.quantity_applied_unit.value
    return None


def _provenance_row(
    *,
    organization_id: uuid.UUID,
    record_id: uuid.UUID,
    field_name: str,
    draft: ProvenanceDraft,
) -> FlightValueProvenance:
    return FlightValueProvenance(
        organization_id=organization_id,
        application_record_id=record_id,
        field_name=field_name,
        source_file_id=draft.source_file_id,
        source_format=draft.source_format,
        source_field=draft.source_field,
        source_value=draft.source_value,
        source_unit=draft.source_unit,
        normalized_value=draft.normalized_value,
        normalized_unit=draft.normalized_unit,
        derivation_type=draft.derivation_type,
        calculation_method=draft.calculation_method,
        calculation_version=draft.calculation_version,
        calculation_crs=draft.calculation_crs,
    )


def _user_entered_row(
    *, organization_id: uuid.UUID, record: ApplicationRecord, field_name: str
) -> FlightValueProvenance:
    value = getattr(record, field_name)
    return _provenance_row(
        organization_id=organization_id,
        record_id=record.id,
        field_name=field_name,
        draft=ProvenanceDraft(
            derivation_type=DerivationType.USER_ENTERED,
            source_format=_USER_INPUT_FORMAT,
            source_field=None,
            source_value=_normalized(value),
            source_unit=None,
            normalized_value=_normalized(value),
            normalized_unit=_normalized_unit(field_name, record),
        ),
    )


async def load_parcel_area_facts(session: AsyncSession, job: Job) -> ParcelAreaFacts | None:
    """The job's parcel coverage, if it has a property with a boundary and
    application flights (docs/adr/0006-parcel-coverage.md); None otherwise."""
    coverage = await compute_job_parcel_coverage(session, job)
    if coverage.result is None or coverage.boundary is None:
        return None
    result = coverage.result
    return ParcelAreaFacts(
        boundary_id=coverage.boundary.id,
        boundary_version=coverage.boundary.version,
        covered_m2=Decimal(str(round(result.covered_m2, 3))),
        flight_count=coverage.application_flight_count,
        flights_without_coverage=len(result.flights_without_coverage),
        calculation_crs=result.calculation_crs,
        algorithm_version=result.algorithm_version,
    )


async def load_application_flight_facts(session: AsyncSession, job_id: uuid.UUID) -> list[FlightFacts]:
    """The job's `application` flights, with what each can contribute to a
    record. Reconnaissance flights carry no application data
    (FLIGHT_DATA_SPEC.md §7) and are left out. Three queries in total,
    regardless of the number of flights."""
    flights = (
        (
            await session.execute(
                select(Flight)
                .where(Flight.job_id == job_id, Flight.flight_type == FlightType.APPLICATION)
                .order_by(Flight.started_at.asc().nullslast(), Flight.created_at.asc())
            )
        )
        .scalars()
        .all()
    )
    if not flights:
        return []
    flight_ids = [f.id for f in flights]

    primary_rows = await session.execute(
        select(FlightSourceLink.flight_id, FlightSourceLink.source_file_id).where(
            FlightSourceLink.flight_id.in_(flight_ids), FlightSourceLink.role == FlightSourceRole.PRIMARY
        )
    )
    primary_file_by_flight = dict(primary_rows.all())

    provenance_rows = (
        (
            await session.execute(
                select(FlightValueProvenance)
                .where(FlightValueProvenance.flight_id.in_(flight_ids))
                .order_by(FlightValueProvenance.created_at.asc())
            )
        )
        .scalars()
        .all()
    )
    derivations: dict[uuid.UUID, dict[str, DerivationType]] = {fid: {} for fid in flight_ids}
    calculations: dict[uuid.UUID, dict[str, tuple[str | None, int | None]]] = {fid: {} for fid in flight_ids}
    for row in provenance_rows:  # ascending, so the newest row per field wins
        derivations[row.flight_id][row.field_name] = row.derivation_type
        calculations[row.flight_id][row.field_name] = (row.calculation_method, row.calculation_version)

    def _decimal(value: object) -> Decimal | None:
        return None if value is None else Decimal(str(value))

    return [
        FlightFacts(
            flight_id=flight.id,
            source_format=flight.source_format.value,
            primary_source_file_id=primary_file_by_flight.get(flight.id),
            started_at=flight.started_at,
            covered_area_m2=_decimal(flight.covered_area_m2),
            application_volume_liters=_decimal(flight.application_volume_liters),
            application_product=flight.application_product,
            application_dosage_value=_decimal(flight.application_dosage_value),
            application_dosage_unit=flight.application_dosage_unit,
            aircraft_manufacturer=flight.aircraft_manufacturer,
            aircraft_model=flight.aircraft_model,
            aircraft_identifier=flight.aircraft_identifier,
            pilot_name=flight.pilot_name,
            derivations=derivations[flight.id],
            calculations=calculations[flight.id],
        )
        for flight in flights
    ]


async def create_record(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
    job_id: uuid.UUID,
    type_of_use: TypeOfUse,
    explicit_values: dict[str, object],
    prefill: PrefillResult | None,
    time_zone: str = RECORD_TIME_ZONE,
) -> ApplicationRecord:
    """Create a record: prefilled values first, then the operator's explicit
    values on top. Every filled field gets exactly one provenance row saying
    where its value came from."""
    ensure_supported_type(type_of_use)
    record = ApplicationRecord(
        organization_id=organization_id,
        job_id=job_id,
        type_of_use=type_of_use,
        created_by_user_id=user_id,
        time_zone=prefill.time_zone if prefill is not None else time_zone,
    )
    if prefill is not None:
        for field_name, proposed in prefill.values.items():
            setattr(record, field_name, proposed.value)
    for field_name, value in explicit_values.items():
        setattr(record, field_name, value)

    session.add(record)
    await session.flush()

    for field_name in RECORD_VALUE_FIELDS:
        if field_name in explicit_values:
            if explicit_values[field_name] is None:
                continue  # explicitly left empty at creation: nothing to record
            session.add(
                _user_entered_row(organization_id=organization_id, record=record, field_name=field_name)
            )
        elif prefill is not None and field_name in prefill.values:
            session.add(
                _provenance_row(
                    organization_id=organization_id,
                    record_id=record.id,
                    field_name=field_name,
                    draft=prefill.values[field_name].provenance,
                )
            )
    await session.flush()
    return record


def apply_update(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    record: ApplicationRecord,
    changes: dict[str, object],
) -> list[str]:
    """Apply a PATCH. Returns the names of fields whose value actually
    changed; each gets a new USER_ENTERED provenance row (append-only - the
    previous rows stay as history)."""
    changed: list[str] = []
    for field_name, value in changes.items():
        if field_name not in RECORD_VALUE_FIELDS:
            continue
        if _same_value(getattr(record, field_name), value):
            continue
        setattr(record, field_name, value)
        changed.append(field_name)
    for field_name in changed:
        session.add(_user_entered_row(organization_id=organization_id, record=record, field_name=field_name))
    return changed


def void_record(record: ApplicationRecord, *, user_id: uuid.UUID, reason: str) -> None:
    record.voided_at = datetime.now(UTC)
    record.voided_by_user_id = user_id
    record.void_reason = reason


def completeness(record: ApplicationRecord) -> tuple[list[str], list[str]]:
    missing = [f for f in REQUIRED_FIELDS_SURFACE_AREA if getattr(record, f) is None]
    check_label = [f for f in CHECK_LABEL_FIELDS_SURFACE_AREA if getattr(record, f) is None]
    return missing, check_label


async def latest_provenance(
    session: AsyncSession, record_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, dict[str, FlightValueProvenance]]:
    """Newest provenance row per (record, field), in one query."""
    result: dict[uuid.UUID, dict[str, FlightValueProvenance]] = {rid: {} for rid in record_ids}
    if not record_ids:
        return result
    rows = (
        (
            await session.execute(
                select(FlightValueProvenance)
                .where(FlightValueProvenance.application_record_id.in_(record_ids))
                .order_by(FlightValueProvenance.created_at.asc(), FlightValueProvenance.id.asc())
            )
        )
        .scalars()
        .all()
    )
    for row in rows:
        result[row.application_record_id][row.field_name] = row
    return result


def to_response(
    record: ApplicationRecord,
    provenance: dict[str, FlightValueProvenance],
    *,
    prefill_notes: Iterable[str] = (),
) -> ApplicationRecordResponse:
    missing, check_label = completeness(record)

    def _float(value: object) -> float | None:
        return None if value is None else float(value)  # type: ignore[arg-type]

    return ApplicationRecordResponse(
        id=record.id,
        job_id=record.job_id,
        type_of_use=record.type_of_use,
        product_name=record.product_name,
        authorisation_number=record.authorisation_number,
        application_date=record.application_date,
        started_at=record.started_at,
        time_zone=record.time_zone,
        dose_value=_float(record.dose_value),
        dose_unit=record.dose_unit,
        parcel_reference=record.parcel_reference,
        area_treated_m2=_float(record.area_treated_m2),
        crop_name=record.crop_name,
        crop_eppo_code=record.crop_eppo_code,
        growth_stage_bbch=record.growth_stage_bbch,
        applicator_name=record.applicator_name,
        equipment=record.equipment,
        quantity_applied_value=_float(record.quantity_applied_value),
        quantity_applied_unit=record.quantity_applied_unit,
        created_by_user_id=record.created_by_user_id,
        created_at=record.created_at,
        updated_at=record.updated_at,
        voided_at=record.voided_at,
        void_reason=record.void_reason,
        missing_fields=missing,
        check_label_fields=check_label,
        provenance={
            name: FieldProvenanceResponse.model_validate(row)
            for name, row in provenance.items()
            # A field whose newest provenance says it was cleared carries no
            # value to explain; leave it out rather than show an empty origin.
            if getattr(record, name, None) is not None
        },
        prefill_notes=list(prefill_notes),
    )


# --- customer copy (Article 4 of 2023/564; ADR 0005 §5) ---------------------

# The fields in the customer copy, in Annex A order. applicator_name is
# deliberately absent: personal data, internal only (SECURITY.md §22).
EXPORT_FIELDS: tuple[str, ...] = (
    "type_of_use",
    "product_name",
    "authorisation_number",
    "application_date",
    "started_at",
    "dose_value",
    "dose_unit",
    "parcel_reference",
    "area_treated_ha",
    "crop_name",
    "crop_eppo_code",
    "growth_stage_bbch",
    "equipment",
    "quantity_applied_value",
    "quantity_applied_unit",
)

_ORIGIN_LABELS: dict[DerivationType, str] = {
    DerivationType.SOURCE: "flight_data",
    DerivationType.CALCULATED: "calculated_from_flight_data",
    DerivationType.INFERRED: "inferred",
    DerivationType.USER_ENTERED: "entered_by_operator",
    DerivationType.EXTERNAL_REFERENCE: "external_reference",
}

_M2_PER_HECTARE = Decimal(10_000)


def _area_ha(record: ApplicationRecord) -> Decimal | None:
    if record.area_treated_m2 is None:
        return None
    return (Decimal(str(record.area_treated_m2)) / _M2_PER_HECTARE).quantize(Decimal("0.0001"))


@dataclass(frozen=True)
class ExportContext:
    job_reference: str
    customer_name: str | None
    property_name: str | None
    generated_at: datetime


def _local_start_time(record: ApplicationRecord) -> str | None:
    """Hour and minute in the record's own time zone - the "start time
    (hour)" of Annex A item 2 - next to the full UTC timestamp."""
    if record.started_at is None:
        return None
    return record.started_at.astimezone(ZoneInfo(record.time_zone)).strftime("%H:%M")


def _export_value(record: ApplicationRecord, field_name: str) -> object:
    if field_name == "area_treated_ha":
        return _area_ha(record)
    return getattr(record, field_name)


def _origin(provenance: dict[str, FlightValueProvenance], field_name: str) -> str | None:
    source_field = "area_treated_m2" if field_name == "area_treated_ha" else field_name
    row = provenance.get(source_field)
    return _ORIGIN_LABELS[row.derivation_type] if row is not None else None


def build_export_json(
    context: ExportContext,
    records: Sequence[ApplicationRecord],
    provenance: dict[uuid.UUID, dict[str, FlightValueProvenance]],
) -> dict:
    def _json(value: object) -> object:
        if isinstance(value, Decimal):
            return float(value)
        return _normalized(value) if not isinstance(value, int | float | type(None)) else value

    entries = []
    for record in records:
        prov = provenance.get(record.id, {})
        missing, check_label = completeness(record)
        entries.append(
            {
                "record_id": str(record.id),
                "fields": {
                    name: {"value": _json(_export_value(record, name)), "origin": _origin(prov, name)}
                    for name in EXPORT_FIELDS
                },
                "start_time_local": _local_start_time(record),
                "time_zone": record.time_zone,
                "missing_fields": missing,
                "check_label_fields": check_label,
            }
        )
    return {
        "document": "Plant protection product use records (Implementing Regulation (EU) 2023/564)",
        "job_reference": context.job_reference,
        "customer": context.customer_name,
        "property": context.property_name,
        "generated_at": context.generated_at.isoformat(),
        "units": {
            "area_treated_ha": "ha",
            "dose_value": "see dose_unit",
            "quantity_applied_value": "see quantity_applied_unit",
        },
        "note": (
            "Fields marked missing are empty in the operator's record. "
            "This export states recorded values only; it is not a statement of legal compliance."
        ),
        "records": entries,
    }


# Spreadsheet programs execute a cell that starts with one of these as a
# formula ("CSV injection"). Operator-entered text (product name, parcel
# reference, equipment...) ends up in a file the customer opens, so text
# cells starting with one of them are prefixed with an apostrophe, the
# OWASP-recommended neutralisation. Numbers and dates never start with these.
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _csv_safe(value: str) -> str:
    return f"'{value}" if value.startswith(_FORMULA_PREFIXES) else value


def build_export_csv(
    records: Sequence[ApplicationRecord],
    provenance: dict[uuid.UUID, dict[str, FlightValueProvenance]],
) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    header = ["record_id", *EXPORT_FIELDS, "start_time_local", "time_zone"]
    header += [f"{name}_origin" for name in EXPORT_FIELDS if name != "type_of_use"]
    writer.writerow(header)
    for record in records:
        prov = provenance.get(record.id, {})
        values = [_csv_safe(_normalized(_export_value(record, name)) or "") for name in EXPORT_FIELDS]
        origins = [_origin(prov, name) or "" for name in EXPORT_FIELDS if name != "type_of_use"]
        writer.writerow(
            [str(record.id), *values, _local_start_time(record) or "", record.time_zone, *origins]
        )
    return buffer.getvalue()


__all__ = [
    "ExportContext",
    "UnsupportedTypeOfUseError",
    "apply_update",
    "build_export_csv",
    "build_export_json",
    "completeness",
    "create_record",
    "ensure_supported_type",
    "latest_provenance",
    "load_application_flight_facts",
    "to_response",
    "void_record",
]
