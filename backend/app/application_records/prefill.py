"""Propose Application record values from a job's application flights.

Pure functions over plain data, so the rules can be unit-tested without a
database (docs/adr/0005-application-record.md §3, §6). The rules are
deliberately conservative: a value is only proposed when every application
flight in the job supplies it (or agrees on it). A value missing on any one
flight leaves the field empty with a note - never a partial sum presented
as the whole (ARCHITECTURE.md §2.4).
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from app.application_records.models import QuantityUnit
from app.flights.normalization.models import DerivationType
from app.organizations.time_zone import DEFAULT_TIME_ZONE

# Local time zone used to turn a UTC flight start into the date and hour the
# regulation asks for. Fixed for now and stated in every derived value's
# provenance (ADR 0005 §6); a per-organization setting is in docs/BACKLOG.md.
# The default for callers that do not pass the organization's zone; the
# zone actually used is recorded on the PrefillResult and the record.
RECORD_TIME_ZONE = DEFAULT_TIME_ZONE
# 2: applicator_name lists every pilot when the flights name different ones
#    (docs/adr/0018-multi-aircraft-jobs.md); before, it stayed empty.
PREFILL_VERSION = 2

_SOURCE_FIELD_MAX = 200
_NORMALIZED_VALUE_MAX = 200


@dataclass(frozen=True)
class FlightFacts:
    """What one application Flight can contribute to an Application record."""

    flight_id: uuid.UUID
    source_format: str
    primary_source_file_id: uuid.UUID | None
    started_at: datetime | None
    covered_area_m2: Decimal | None
    application_volume_liters: Decimal | None
    application_product: str | None
    application_dosage_value: Decimal | None
    application_dosage_unit: str | None
    aircraft_manufacturer: str | None
    aircraft_model: str | None
    aircraft_identifier: str | None
    pilot_name: str | None
    # The flight's own derivation type per field, from its newest provenance
    # row - so a copied value keeps saying whether it was measured or
    # calculated. Fields without a provenance row fall back to the defaults
    # in _DEFAULT_DERIVATION.
    derivations: dict[str, DerivationType] = field(default_factory=dict)
    # (calculation_method, calculation_version) of the flight's newest
    # provenance row per field, for values the flight itself calculated -
    # copied along so a CALCULATED value never loses its method
    # (FLIGHT_DATA_SPEC.md §15: method and version are required).
    calculations: dict[str, tuple[str | None, int | None]] = field(default_factory=dict)


@dataclass(frozen=True)
class ParcelAreaFacts:
    """The job's parcel coverage (docs/adr/0006-parcel-coverage.md): the area
    of the parcel its application flights covered, counted once and only
    inside the parcel boundary."""

    boundary_id: uuid.UUID
    boundary_version: int
    covered_m2: Decimal
    flight_count: int
    flights_without_coverage: int
    calculation_crs: str
    algorithm_version: int


@dataclass(frozen=True)
class ProvenanceDraft:
    derivation_type: DerivationType
    source_format: str | None
    source_field: str | None
    source_value: str | None
    source_unit: str | None
    normalized_value: str | None
    normalized_unit: str | None
    calculation_method: str | None = None
    calculation_version: int | None = None
    source_file_id: uuid.UUID | None = None
    calculation_crs: str | None = None


@dataclass(frozen=True)
class ProposedValue:
    value: object
    provenance: ProvenanceDraft


@dataclass
class PrefillResult:
    values: dict[str, ProposedValue] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    # The zone the local date was derived in; stored on the record.
    time_zone: str = DEFAULT_TIME_ZONE


_DEFAULT_DERIVATION: dict[str, DerivationType] = {
    "started_at": DerivationType.SOURCE,
    "covered_area_m2": DerivationType.CALCULATED,
    "application_volume_liters": DerivationType.SOURCE,
    "application_product": DerivationType.SOURCE,
    "application_dosage_value": DerivationType.SOURCE,
    "aircraft_manufacturer": DerivationType.SOURCE,
    "pilot_name": DerivationType.SOURCE,
}


def _truncate(text: str | None, limit: int) -> str | None:
    if text is None or len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


def _source_fields(flights: Sequence[FlightFacts], flight_field: str) -> str:
    return _truncate(",".join(f"flight:{f.flight_id}.{flight_field}" for f in flights), _SOURCE_FIELD_MAX)


def _derivation(flight: FlightFacts, flight_field: str) -> DerivationType:
    return flight.derivations.get(flight_field, _DEFAULT_DERIVATION.get(flight_field, DerivationType.SOURCE))


def _copied(
    flight: FlightFacts,
    flight_field: str,
    value: object,
    *,
    normalized_value: str | None,
    normalized_unit: str | None,
    source_value: str | None = None,
    source_unit: str | None = None,
    calculation_method: str | None = None,
) -> ProposedValue:
    """A value copied from exactly one flight keeps that flight's own
    derivation type and points at its primary source file."""
    derivation = _derivation(flight, flight_field)
    version: int | None = PREFILL_VERSION if calculation_method else None
    if calculation_method is None and derivation in (DerivationType.CALCULATED, DerivationType.INFERRED):
        flight_method, flight_version = flight.calculations.get(flight_field, (None, None))
        calculation_method = f"copied from flight; flight value: {flight_method or 'method not recorded'}"
        version = flight_version
    return ProposedValue(
        value=value,
        provenance=ProvenanceDraft(
            derivation_type=DerivationType.CALCULATED if calculation_method else derivation,
            source_format=flight.source_format,
            source_field=_truncate(f"flight:{flight.flight_id}.{flight_field}", _SOURCE_FIELD_MAX),
            source_value=source_value if source_value is not None else normalized_value,
            source_unit=source_unit if source_unit is not None else normalized_unit,
            normalized_value=_truncate(normalized_value, _NORMALIZED_VALUE_MAX),
            normalized_unit=normalized_unit,
            calculation_method=_truncate(calculation_method, _SOURCE_FIELD_MAX),
            calculation_version=version,
            source_file_id=flight.primary_source_file_id,
        ),
    )


def _combined(
    flights: Sequence[FlightFacts],
    flight_field: str,
    value: object,
    *,
    normalized_value: str | None,
    normalized_unit: str | None,
    calculation_method: str,
) -> ProposedValue:
    """A value computed from several flights is CALCULATED, with the method
    stated, and lists every contributing flight in source_field."""
    return ProposedValue(
        value=value,
        provenance=ProvenanceDraft(
            derivation_type=DerivationType.CALCULATED,
            source_format="flights",
            source_field=_source_fields(flights, flight_field),
            source_value=None,
            source_unit=None,
            normalized_value=_truncate(normalized_value, _NORMALIZED_VALUE_MAX),
            normalized_unit=normalized_unit,
            calculation_method=calculation_method,
            calculation_version=PREFILL_VERSION,
        ),
    )


def local_date(moment: datetime, time_zone: str = RECORD_TIME_ZONE) -> date:
    return moment.astimezone(ZoneInfo(time_zone)).date()


def _all_present(flights: Sequence[FlightFacts], attribute: str) -> bool:
    return all(getattr(f, attribute) is not None for f in flights)


def _missing_note(label: str, flights: Sequence[FlightFacts], attribute: str) -> str:
    missing = sum(1 for f in flights if getattr(f, attribute) is None)
    return f"{label}: not available on {missing} of {len(flights)} application flight(s); left empty"


def _prefill_timing(flights: Sequence[FlightFacts], result: PrefillResult) -> None:
    time_zone = result.time_zone
    if not _all_present(flights, "started_at"):
        result.notes.append(_missing_note("Date and start time", flights, "started_at"))
        return
    local_dates = {local_date(f.started_at, time_zone) for f in flights}  # type: ignore[arg-type]
    if len(local_dates) > 1:
        result.notes.append(
            f"Date and start time: the application flights fall on {len(local_dates)} different "
            f"dates ({time_zone}); record each date as its own use. Left empty"
        )
        return

    earliest = min(flights, key=lambda f: f.started_at)  # type: ignore[arg-type,return-value]
    started_at = earliest.started_at
    assert started_at is not None  # narrowed by _all_present above
    single = len(flights) == 1
    result.values["started_at"] = _copied(
        earliest,
        "started_at",
        started_at,
        normalized_value=started_at.isoformat(),
        normalized_unit=None,
        calculation_method=None if single else f"earliest started_at of {len(flights)} application flights",
    )
    the_date = local_date(started_at, time_zone)
    result.values["application_date"] = _copied(
        earliest,
        "started_at",
        the_date,
        normalized_value=the_date.isoformat(),
        normalized_unit=None,
        source_value=started_at.isoformat(),
        source_unit=None,
        calculation_method=f"local date of started_at in {time_zone}",
    )


def _prefill_area_from_parcel(parcel: ParcelAreaFacts, result: PrefillResult) -> None:
    area = parcel.covered_m2
    result.values["area_treated_m2"] = ProposedValue(
        value=area,
        provenance=ProvenanceDraft(
            derivation_type=DerivationType.CALCULATED,
            source_format="parcel_coverage",
            source_field=f"property_boundary:{parcel.boundary_id} (version {parcel.boundary_version})",
            source_value=None,
            source_unit=None,
            normalized_value=str(area),
            normalized_unit="m2",
            calculation_method=(
                f"union of the coverage of {parcel.flight_count} application flight(s) within the "
                "parcel boundary; area covered twice or outside the parcel counted once or not at all "
                "(docs/adr/0006-parcel-coverage.md)"
            ),
            calculation_version=parcel.algorithm_version,
            calculation_crs=parcel.calculation_crs,
        ),
    )
    result.notes.append(
        f"Area treated: the part of the parcel (boundary version {parcel.boundary_version}) "
        "covered by the flights, calculated from route and spray width - turns and transits count "
        "as covered, so check it before confirming"
    )


def _prefill_area(
    flights: Sequence[FlightFacts], result: PrefillResult, parcel: ParcelAreaFacts | None = None
) -> None:
    # With a parcel boundary, the area within it is the better figure: it
    # does not count overlap twice nor spraying beyond the parcel. Only when
    # every application flight has coverage - a partial union would understate.
    if parcel is not None and parcel.flights_without_coverage == 0 and parcel.covered_m2 > 0:
        _prefill_area_from_parcel(parcel, result)
        return
    if not _all_present(flights, "covered_area_m2"):
        result.notes.append(_missing_note("Area treated", flights, "covered_area_m2"))
        return
    if len(flights) == 1:
        [flight] = flights
        area = flight.covered_area_m2
        result.values["area_treated_m2"] = _copied(
            flight, "covered_area_m2", area, normalized_value=str(area), normalized_unit="m2"
        )
        return
    total = sum((f.covered_area_m2 for f in flights), Decimal(0))  # type: ignore[misc]
    result.values["area_treated_m2"] = _combined(
        flights,
        "covered_area_m2",
        total,
        normalized_value=str(total),
        normalized_unit="m2",
        calculation_method=(
            f"sum of covered_area_m2 over {len(flights)} application flights; "
            "area covered by more than one flight is counted more than once"
        ),
    )
    result.notes.append(
        "Area treated: summed over several flights - check for overlap between flights before confirming"
    )


def _prefill_quantity(flights: Sequence[FlightFacts], result: PrefillResult) -> None:
    if not any(f.application_volume_liters is not None for f in flights):
        return  # nothing to say: the flights carry no volume at all
    if not _all_present(flights, "application_volume_liters"):
        result.notes.append(_missing_note("Quantity applied", flights, "application_volume_liters"))
        return
    result.notes.append(
        "Quantity applied: the spray liquid the drone(s) measured (product plus water), not the "
        "quantity of product"
    )
    if len(flights) == 1:
        [flight] = flights
        volume = flight.application_volume_liters
        result.values["quantity_applied_value"] = _copied(
            flight, "application_volume_liters", volume, normalized_value=str(volume), normalized_unit="L"
        )
    else:
        total = sum((f.application_volume_liters for f in flights), Decimal(0))  # type: ignore[misc]
        result.values["quantity_applied_value"] = _combined(
            flights,
            "application_volume_liters",
            total,
            normalized_value=str(total),
            normalized_unit="L",
            calculation_method=f"sum of application_volume_liters over {len(flights)} application flights",
        )
    unit_source = result.values["quantity_applied_value"].provenance
    result.values["quantity_applied_unit"] = ProposedValue(
        value=QuantityUnit.LITRES,
        provenance=ProvenanceDraft(
            derivation_type=unit_source.derivation_type,
            source_format=unit_source.source_format,
            source_field=unit_source.source_field,
            source_value=None,
            source_unit=None,
            normalized_value=QuantityUnit.LITRES.value,
            normalized_unit=None,
            calculation_method=unit_source.calculation_method,
            calculation_version=unit_source.calculation_version,
            source_file_id=unit_source.source_file_id,
        ),
    )


def _agreed_value(flights: Sequence[FlightFacts], attribute: str) -> object | None:
    """The single value every flight reports for `attribute`, or None if any
    flight lacks it or the flights disagree."""
    values = {getattr(f, attribute) for f in flights}
    if len(values) == 1:
        (only,) = values
        return only
    return None


def _prefill_product_and_dose(flights: Sequence[FlightFacts], result: PrefillResult) -> None:
    product = _agreed_value(flights, "application_product")
    if product is not None:
        first = flights[0]
        result.values["product_name"] = _copied(
            first, "application_product", product, normalized_value=str(product), normalized_unit=None
        )
    elif any(f.application_product for f in flights):
        result.notes.append("Product name: the flights report different products or not all report one")

    # Annex A item 3 is the amount of *product* per hectare. A drone only
    # measures liquid: its "dosage"/application rate (XAG "dosage" in
    # ml/m², DJI application rate) is spray liquid - product plus water -
    # per area. 44.7 L/ha of liquid can carry 1.5 L/ha of product. The
    # product dose comes from the tank mix and is never prefilled from
    # flight data; the note tells the operator why the field is empty.
    rates = {
        (str(f.application_dosage_value), str(f.application_dosage_unit))
        for f in flights
        if f.application_dosage_value is not None
    }
    if rates:
        shown = ", ".join(f"{value} {unit}" for value, unit in sorted(rates))
        result.notes.append(
            f"Dose: the flights report a spray rate of {shown} - spray liquid (product plus water), "
            "not the product dose per hectare the record asks for. Enter the product dose from the "
            "tank mix"
        )


_APPLICATOR_MAX = 200  # ApplicationRecord.applicator_name is String(200)


def _aircraft_label(flight: FlightFacts) -> str | None:
    manufacturer, model = flight.aircraft_manufacturer, flight.aircraft_model
    if model and manufacturer and model.lower().startswith(manufacturer.lower()):
        manufacturer = None  # "DJI" + "DJI Agras T40" reads as "DJI Agras T40"
    parts = [p for p in (manufacturer, model) if p]
    if not parts:
        return None
    label = " ".join(parts)
    if flight.aircraft_identifier:
        label += f" ({flight.aircraft_identifier})"
    return label


def _prefill_equipment_and_applicator(flights: Sequence[FlightFacts], result: PrefillResult) -> None:
    labels = [_aircraft_label(f) for f in flights]
    distinct = list(dict.fromkeys(label for label in labels if label))
    if distinct and all(labels):
        text = "; ".join(distinct)
        if len(flights) == 1:
            result.values["equipment"] = _copied(
                flights[0], "aircraft_manufacturer", text, normalized_value=text, normalized_unit=None
            )
        else:
            result.values["equipment"] = _combined(
                flights,
                "aircraft",
                text,
                normalized_value=text,
                normalized_unit=None,
                calculation_method=f"distinct aircraft of {len(flights)} application flights",
            )

    # Every flight must name a pilot: a list with a gap would read as the
    # full list of who applied. Several drones flown by several pilots give
    # every pilot, in flight order (ADR 0018).
    pilots = [f.pilot_name.strip() if f.pilot_name else None for f in flights]
    if not pilots or not all(pilots):
        return
    distinct_pilots = list(dict.fromkeys(pilots))
    if len(distinct_pilots) == 1:
        only = distinct_pilots[0]
        result.values["applicator_name"] = _copied(
            flights[0], "pilot_name", only, normalized_value=only, normalized_unit=None
        )
        return
    text = "; ".join(distinct_pilots)
    if len(text) > _APPLICATOR_MAX:
        result.notes.append(
            f"Applicator: the flights name {len(distinct_pilots)} pilots, too many to fit the field. "
            "Enter who applied"
        )
        return
    result.values["applicator_name"] = _combined(
        flights,
        "pilot_name",
        text,
        normalized_value=text,
        normalized_unit=None,
        calculation_method=f"distinct pilots of {len(flights)} application flights",
    )


def propose_from_flights(
    flights: Sequence[FlightFacts],
    *,
    time_zone: str = RECORD_TIME_ZONE,
    parcel: ParcelAreaFacts | None = None,
) -> PrefillResult:
    """Propose record values from the job's application flights.

    Only date, start time, area, quantity, equipment, applicator and (when
    the flights agree) product and dose can come from flight data. The
    authorisation number, parcel reference, crop and growth stage never
    appear in a drone export (FLIGHT_DATA_SPEC.md §13) and are always left
    for the operator.
    """
    result = PrefillResult(time_zone=time_zone)
    if not flights:
        result.notes.append("This job has no application flights to take values from")
        return result
    _prefill_timing(flights, result)
    _prefill_area(flights, result, parcel)
    _prefill_quantity(flights, result)
    _prefill_product_and_dose(flights, result)
    _prefill_equipment_and_applicator(flights, result)
    return result


def add_parcel_reference_from_property(
    result: PrefillResult, *, property_id: uuid.UUID, parcel_reference: str | None
) -> None:
    """Annex A item 4 from the job's Property (alembic 0012): entered once by
    the operator on the property, so the derivation stays USER_ENTERED and
    the source names the property. Not from flight data - drone exports
    never carry it (FLIGHT_DATA_SPEC.md §13)."""
    if not parcel_reference:
        return
    result.values["parcel_reference"] = ProposedValue(
        value=parcel_reference,
        provenance=ProvenanceDraft(
            derivation_type=DerivationType.USER_ENTERED,
            source_format="property",
            source_field=f"property:{property_id}.parcel_reference",
            source_value=_truncate(parcel_reference, _NORMALIZED_VALUE_MAX),
            source_unit=None,
            normalized_value=_truncate(parcel_reference, _NORMALIZED_VALUE_MAX),
            normalized_unit=None,
        ),
    )
