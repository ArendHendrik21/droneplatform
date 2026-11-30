"""Normalization: turns ParsedFlightData + CoverageResult into Flight ORM
field values and canonical provenance records (FLIGHT_DATA_SPEC.md §7, §15).
This is the one place ParsedFlightData is translated into the platform's
common flight model - individual parsers never populate ORM objects directly.
"""

import uuid
from dataclasses import dataclass, field

from app.flights.normalization.models import DerivationType, FlightType
from app.flights.parsers.base import EnrichmentRow, ParsedFlightData, TrackPoint
from app.geospatial.coverage import CoverageResult

NORMALIZATION_ALGORITHM_VERSION = 1

# FLIGHT_DATA_SPEC.md §14: only these two warning shapes are application/
# coverage-specific ("application data unavailable (application flights
# only)"); every other warning (route/field-boundary/timestamps missing,
# etc.) applies to both flight types and is never filtered by flight_type.
_APPLICATION_ONLY_WARNING_PREFIXES = ("coverage_unavailable:",)
_APPLICATION_ONLY_WARNINGS = frozenset({"application_data_unavailable"})


def determine_flight_type(parsed: ParsedFlightData) -> FlightType:
    """Decide a Flight's flight_type from what the source parser produced.

    FLIGHT_DATA_SPEC.md §7: set "from the source where a source
    distinguishes survey/mapping tasks from spray/spread tasks, otherwise
    from operator input". Neither the DJI nor XAG parser
    (app.flights.parsers.generic.GenericKmlFlightParser, shared by both
    manufacturer adapters) extracts any field that makes that distinction -
    there is no "mission type" / "survey vs spray" signal in any DJI Agras
    or XAG fixture examined so far, and PROJECT_SPEC.md's "Not validated"
    note (#2, #5) says plainly that what reconnaissance-side source data
    even looks like is not yet confirmed. Guessing from aircraft model
    (e.g. "Agras models are always application") or task_type text would be
    exactly the invented, unverifiable distinction ARCHITECTURE.md §2.4
    rules out - `parsed` is accepted here, not read, so this stays the one
    place to wire in a real signal once one exists, without touching call
    sites.

    No operator-input UI exists yet either (out of scope for this
    milestone - PROJECT_SPEC.md §24 explicitly does not require one for the
    first vertical slice). PROJECT_SPEC.md §24 (MVP Boundary) permits
    exactly the fallback used here: "The first vertical slice may treat
    every imported flight as flight_type = application ... reconnaissance
    flights ... build outward afterward." APPLICATION is therefore the only
    value this can currently return.
    """
    del parsed
    return FlightType.APPLICATION


# How far a source-reported Excel duration may differ from the KML-calculated
# duration before it's worth a quality warning (ADR 0002 decision 3) - not a
# hard validation failure, just a discrepancy worth surfacing to the operator.
DURATION_MISMATCH_TOLERANCE_SECONDS = 5.0


@dataclass(slots=True)
class ProvenanceRecordData:
    field_name: str
    derivation_type: DerivationType
    source_file_id: uuid.UUID | None = None
    source_format: str | None = None
    source_field: str | None = None
    source_value: str | None = None
    source_unit: str | None = None
    normalized_value: str | None = None
    normalized_unit: str | None = None
    calculation_method: str | None = None
    calculation_version: int | None = None
    calculation_crs: str | None = None
    parser_version: str | None = None


@dataclass(slots=True)
class NormalizedFlightResult:
    flight_fields: dict
    provenance_records: list[ProvenanceRecordData]
    quality_warnings: list[str]
    track_points: list[TrackPoint]


def normalize_flight(
    parsed: ParsedFlightData,
    coverage: CoverageResult,
    *,
    source_file_id: uuid.UUID,
    flight_type: FlightType,
) -> NormalizedFlightResult:
    provenance: list[ProvenanceRecordData] = []
    warnings = list(parsed.warnings) + list(coverage.warnings)

    # FLIGHT_DATA_SPEC.md §7, §12, §13, §14: a reconnaissance flight is not
    # expected to carry application/coverage data at all, so its absence is
    # not a quality warning - unlike an application flight, where it is.
    # field_area_m2/"field_area_unavailable" and route/timestamp warnings
    # are NOT filtered here: those apply to both flight types (§10 PROJECT_SPEC.md).
    if flight_type == FlightType.RECONNAISSANCE:
        warnings = [
            w
            for w in warnings
            if w not in _APPLICATION_ONLY_WARNINGS
            and not w.startswith(_APPLICATION_ONLY_WARNING_PREFIXES)
        ]

    def source_prov(
        field_name: str,
        source_field: str,
        source_value: str,
        unit: str | None = None,
        *,
        normalized_value: str | None = None,
        normalized_unit: str | None = None,
    ) -> None:
        # normalized_* differ from source_* only when the parser converted a
        # source unit to the canonical one (ExtractedValue docstring).
        provenance.append(
            ProvenanceRecordData(
                field_name=field_name,
                derivation_type=DerivationType.SOURCE,
                source_file_id=source_file_id,
                source_format=parsed.source_format.value,
                source_field=source_field,
                source_value=source_value,
                source_unit=unit,
                normalized_value=normalized_value if normalized_value is not None else source_value,
                normalized_unit=normalized_unit if normalized_value is not None else unit,
                parser_version=parsed.parser_version,
            )
        )

    def calculated_prov(
        field_name: str,
        normalized_value: str,
        normalized_unit: str | None,
        method: str,
        version: int,
        crs: str | None = None,
    ) -> None:
        provenance.append(
            ProvenanceRecordData(
                field_name=field_name,
                derivation_type=DerivationType.CALCULATED,
                source_file_id=source_file_id,
                source_format=parsed.source_format.value,
                normalized_value=normalized_value,
                normalized_unit=normalized_unit,
                calculation_method=method,
                calculation_version=version,
                calculation_crs=crs,
                parser_version=parsed.parser_version,
            )
        )

    if parsed.route_geometry is not None:
        source_prov("route_geometry", "LineString/gx:Track coordinates", "present", "degrees_wgs84")
    if parsed.field_boundary_geometry is not None:
        source_prov("field_boundary_geometry", "Polygon coordinates", "present", "degrees_wgs84")

    duration_calculable = parsed.started_at is not None and parsed.ended_at is not None
    for value in parsed.extracted_values:
        if value.field_name == "duration_seconds" and duration_calculable:
            # A calculated duration from real timestamps wins; the reported
            # one stays in source_specific_data as a cross-check.
            continue
        source_prov(
            value.field_name,
            value.source_field,
            value.source_value,
            value.source_unit,
            normalized_value=value.normalized_value,
            normalized_unit=value.normalized_unit,
        )

    duration_seconds = None
    if duration_calculable:
        duration_seconds = (parsed.ended_at - parsed.started_at).total_seconds()  # type: ignore[operator]
        calculated_prov(
            "duration_seconds",
            str(duration_seconds),
            "s",
            "ended_at - started_at",
            NORMALIZATION_ALGORITHM_VERSION,
        )
    elif parsed.duration_seconds is not None:
        # Source-reported duration (provenance row added with the other
        # extracted values above).
        duration_seconds = parsed.duration_seconds
    else:
        warnings.append("duration_unavailable: start or end timestamp missing")

    if coverage.field_area_m2 is not None:
        calculated_prov(
            "field_area_m2",
            str(coverage.field_area_m2),
            "m2",
            "field boundary geometry area in per-job UTM projection",
            coverage.algorithm_version,
            coverage.calculation_crs,
        )
    if coverage.covered_area_m2 is not None:
        calculated_prov(
            "covered_area_m2",
            str(coverage.covered_area_m2),
            "m2",
            "route buffered by swath width, intersected with field boundary when available",
            coverage.algorithm_version,
            coverage.calculation_crs,
        )
    if coverage.coverage_percentage is not None:
        calculated_prov(
            "coverage_percentage",
            str(coverage.coverage_percentage),
            "percent",
            "covered_area_m2 / field_area_m2 * 100",
            coverage.algorithm_version,
            coverage.calculation_crs,
        )

    flight_fields = {
        "flight_type": flight_type,
        "source_format": parsed.source_format,
        "parser_version": parsed.parser_version,
        "aircraft_manufacturer": parsed.aircraft_manufacturer,
        "aircraft_model": parsed.aircraft_model,
        "aircraft_identifier": parsed.aircraft_identifier,
        "pilot_name": parsed.pilot_name,
        "started_at": parsed.started_at,
        "ended_at": parsed.ended_at,
        "duration_seconds": duration_seconds,
        "route_geometry": _to_ewkt(parsed.route_geometry),
        "field_boundary_geometry": _to_ewkt(parsed.field_boundary_geometry),
        "coverage_geometry": _to_ewkt(coverage.coverage_geometry),
        "task_type": parsed.task_type,
        "task_metadata": parsed.task_metadata or None,
        "application_product": parsed.application_product,
        "application_dosage_value": parsed.application_dosage_value,
        "application_dosage_unit": parsed.application_dosage_unit,
        "application_volume_liters": parsed.application_volume_liters,
        "field_area_m2": coverage.field_area_m2,
        "covered_area_m2": coverage.covered_area_m2,
        "coverage_percentage": coverage.coverage_percentage,
        "uncovered_area_m2": coverage.uncovered_area_m2,
        "calculation_crs": coverage.calculation_crs,
        "analysis_algorithm_version": (
            coverage.algorithm_version if coverage.covered_area_m2 is not None else None
        ),
        "source_specific_data": parsed.source_specific_data or None,
        "quality_warnings": sorted(set(warnings)),
    }

    if flight_type == FlightType.RECONNAISSANCE:
        # FLIGHT_DATA_SPEC.md §7: "reconnaissance flights are not expected to
        # carry application or coverage data at all" - forced None here
        # rather than left to incidentally be None, so this holds even if a
        # future parser path ever produced one of these for a reconnaissance
        # flight.
        for reconnaissance_excluded_field in (
            "application_product",
            "application_dosage_value",
            "application_dosage_unit",
            "application_volume_liters",
            "covered_area_m2",
            "coverage_percentage",
            "uncovered_area_m2",
            "coverage_geometry",
            "analysis_algorithm_version",
        ):
            flight_fields[reconnaissance_excluded_field] = None

    return NormalizedFlightResult(
        flight_fields=flight_fields,
        provenance_records=provenance,
        quality_warnings=warnings,
        track_points=parsed.track_points,
    )


@dataclass(slots=True)
class EnrichmentMergeResult:
    field_updates: dict = field(default_factory=dict)
    provenance_records: list[ProvenanceRecordData] = field(default_factory=list)
    quality_warnings: list[str] = field(default_factory=list)


@dataclass(slots=True)
class CurrentFlightState:
    """The subset of an existing Flight's fields an enrichment merge needs to
    read before deciding what to fill (ADR 0002 decision 3: fill gaps, never
    overwrite a value the primary source already established).
    """

    pilot_name: str | None
    task_type: str | None
    started_at: object | None
    ended_at: object | None
    duration_seconds: float | None
    source_specific_data: dict | None


def merge_enrichment_row(
    row: EnrichmentRow,
    current: CurrentFlightState,
    *,
    source_file_id: uuid.UUID,
    source_format: str,
    manufacturer_key: str,
) -> EnrichmentMergeResult:
    """Build the field updates/provenance for merging one matched enrichment
    row into an existing Flight. Never overwrites a field the primary source
    already set (ADR 0002 decision 3) - only fills a currently-None gap, or
    (for fields with no primary-source equivalent at all, like battery serial
    number) writes into source_specific_data, namespaced separately from the
    primary source's own namespace so the two are never confused.
    """
    result = EnrichmentMergeResult()

    def source_prov(field_name: str, source_field_name: str, source_value: str) -> None:
        result.provenance_records.append(
            ProvenanceRecordData(
                field_name=field_name,
                derivation_type=DerivationType.SOURCE,
                source_file_id=source_file_id,
                source_format=source_format,
                source_field=source_field_name,
                source_value=source_value,
                normalized_value=source_value,
            )
        )

    if current.pilot_name is None and row.pilot_name:
        result.field_updates["pilot_name"] = row.pilot_name
        source_prov("pilot_name", "Pliot Name", row.pilot_name)

    if current.task_type is None and row.task_type:
        result.field_updates["task_type"] = row.task_type
        source_prov("task_type", "Task Type", row.task_type)

    if current.started_at is None and row.started_at is not None:
        result.field_updates["started_at"] = row.started_at
        source_prov("started_at", "Flight time", str(row.started_at))

    if current.ended_at is None and row.ended_at is not None:
        result.field_updates["ended_at"] = row.ended_at
        source_prov("ended_at", "Flight time", str(row.ended_at))

    existing_enrichment_data = (current.source_specific_data or {}).get(manufacturer_key, {})
    enrichment_data = dict(existing_enrichment_data)
    if row.battery_serial_number:
        enrichment_data["Battery SN"] = row.battery_serial_number
    if row.aircraft_nickname:
        enrichment_data["Aircraft name"] = row.aircraft_nickname
    # Only a field_update when the computed value actually differs from what
    # is already stored - reprocessing identical enrichment content must not
    # look like a change just because a value is present (idempotency).
    if enrichment_data and enrichment_data != existing_enrichment_data:
        merged_specific = dict(current.source_specific_data or {})
        merged_specific[manufacturer_key] = enrichment_data
        result.field_updates["source_specific_data"] = merged_specific

    if (
        current.duration_seconds is not None
        and row.duration_seconds is not None
        and abs(current.duration_seconds - row.duration_seconds) > DURATION_MISMATCH_TOLERANCE_SECONDS
    ):
        result.quality_warnings.append(
            f"duration_mismatch_between_kml_and_excel: kml={current.duration_seconds}s "
            f"excel={row.duration_seconds}s"
        )

    result.quality_warnings.extend(f"excel_row_{row.row_index}:{w}" for w in row.warnings)

    return result


def _to_ewkt(geometry) -> str | None:
    """GeoAlchemy2 accepts WKT/EWKT strings for geometry columns on insert."""
    if geometry is None:
        return None
    return f"SRID=4326;{geometry.wkt}"
