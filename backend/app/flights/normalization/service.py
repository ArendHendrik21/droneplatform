"""Normalization: turns ParsedFlightData + CoverageResult into Flight ORM
field values and canonical provenance records (FLIGHT_DATA_SPEC.md §7, §15).
This is the one place ParsedFlightData is translated into the platform's
common flight model - individual parsers never populate ORM objects directly.
"""

import uuid
from dataclasses import dataclass

from app.flights.normalization.models import DerivationType
from app.flights.parsers.base import ParsedFlightData, TrackPoint
from app.geospatial.coverage import CoverageResult

NORMALIZATION_ALGORITHM_VERSION = 1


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
) -> NormalizedFlightResult:
    provenance: list[ProvenanceRecordData] = []
    warnings = list(parsed.warnings) + list(coverage.warnings)

    def source_prov(field_name: str, source_field: str, source_value: str, unit: str | None = None) -> None:
        provenance.append(
            ProvenanceRecordData(
                field_name=field_name,
                derivation_type=DerivationType.SOURCE,
                source_file_id=source_file_id,
                source_format=parsed.source_format.value,
                source_field=source_field,
                source_value=source_value,
                source_unit=unit,
                normalized_value=source_value,
                normalized_unit=unit,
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

    for value in parsed.extracted_values:
        source_prov(value.field_name, value.source_field, value.source_value, value.source_unit)

    duration_seconds = None
    if parsed.started_at and parsed.ended_at:
        duration_seconds = (parsed.ended_at - parsed.started_at).total_seconds()
        calculated_prov(
            "duration_seconds",
            str(duration_seconds),
            "s",
            "ended_at - started_at",
            NORMALIZATION_ALGORITHM_VERSION,
        )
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
        "source_format": parsed.source_format,
        "parser_version": parsed.parser_version,
        "aircraft_manufacturer": parsed.aircraft_manufacturer,
        "aircraft_model": parsed.aircraft_model,
        "aircraft_identifier": parsed.aircraft_identifier,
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

    return NormalizedFlightResult(
        flight_fields=flight_fields,
        provenance_records=provenance,
        quality_warnings=warnings,
        track_points=parsed.track_points,
    )


def _to_ewkt(geometry) -> str | None:
    """GeoAlchemy2 accepts WKT/EWKT strings for geometry columns on insert."""
    if geometry is None:
        return None
    return f"SRID=4326;{geometry.wkt}"
