import uuid
from datetime import UTC, datetime

from shapely.geometry import LineString, Polygon

from app.flights.ingestion.models import SourceFormat
from app.flights.normalization.models import DerivationType
from app.flights.normalization.service import normalize_flight
from app.flights.parsers.base import ExtractedValue, ParsedFlightData, TrackPoint
from app.geospatial.coverage import CoverageResult


def _make_parsed(**overrides) -> ParsedFlightData:
    defaults = dict(
        source_format=SourceFormat.DJI_KML,
        parser_version="1",
        aircraft_manufacturer="DJI",
        aircraft_model="DJI Agras T40",
        started_at=datetime(2026, 6, 1, 8, 0, tzinfo=UTC),
        ended_at=datetime(2026, 6, 1, 8, 5, tzinfo=UTC),
        route_geometry=LineString([(0, 0), (1, 1)]),
        field_boundary_geometry=Polygon([(0, 0), (1, 0), (1, 1), (0, 1)]),
        extracted_values=[
            ExtractedValue(
                field_name="aircraft_model", source_field="DroneModel", source_value="DJI Agras T40"
            ),
        ],
        warnings=[],
    )
    defaults.update(overrides)
    return ParsedFlightData(**defaults)


def _make_coverage(**overrides) -> CoverageResult:
    defaults = dict(
        field_area_m2=10_000.0,
        covered_area_m2=8_000.0,
        coverage_percentage=80.0,
        uncovered_area_m2=2_000.0,
        calculation_crs="EPSG:32631",
        warnings=[],
    )
    defaults.update(overrides)
    return CoverageResult(**defaults)


def test_normalize_computes_duration_as_calculated_provenance() -> None:
    result = normalize_flight(_make_parsed(), _make_coverage(), source_file_id=uuid.uuid4())

    assert result.flight_fields["duration_seconds"] == 300.0
    duration_prov = next(p for p in result.provenance_records if p.field_name == "duration_seconds")
    assert duration_prov.derivation_type == DerivationType.CALCULATED
    assert duration_prov.calculation_method == "ended_at - started_at"


def test_normalize_marks_source_extracted_values_as_source() -> None:
    result = normalize_flight(_make_parsed(), _make_coverage(), source_file_id=uuid.uuid4())

    model_prov = next(p for p in result.provenance_records if p.field_name == "aircraft_model")
    assert model_prov.derivation_type == DerivationType.SOURCE
    assert model_prov.source_field == "DroneModel"


def test_normalize_marks_coverage_values_as_calculated_with_crs() -> None:
    result = normalize_flight(_make_parsed(), _make_coverage(), source_file_id=uuid.uuid4())

    coverage_prov = next(p for p in result.provenance_records if p.field_name == "covered_area_m2")
    assert coverage_prov.derivation_type == DerivationType.CALCULATED
    assert coverage_prov.calculation_crs == "EPSG:32631"


def test_normalize_passes_through_track_points_unchanged() -> None:
    points = [
        TrackPoint(
            sequence_index=0,
            recorded_at=datetime(2026, 6, 1, 8, 0, tzinfo=UTC),
            longitude=5.12,
            latitude=52.09,
            altitude_m=30.0,
        ),
        TrackPoint(
            sequence_index=1,
            recorded_at=datetime(2026, 6, 1, 8, 0, 10, tzinfo=UTC),
            longitude=5.13,
            latitude=52.10,
            altitude_m=None,
        ),
    ]
    result = normalize_flight(
        _make_parsed(track_points=points), _make_coverage(), source_file_id=uuid.uuid4()
    )

    assert result.track_points == points
    # Track points are not scalar Flight fields or provenance rows - they
    # are persisted to their own table (see app/processing/tasks.py).
    assert "track_points" not in result.flight_fields
    assert not any(p.field_name == "track_points" for p in result.provenance_records)
    assert result.flight_fields["covered_area_m2"] == 8_000.0
    assert result.flight_fields["coverage_percentage"] == 80.0


def test_normalize_missing_duration_is_warned_not_zero() -> None:
    parsed = _make_parsed(started_at=None, ended_at=None)
    result = normalize_flight(parsed, _make_coverage(), source_file_id=uuid.uuid4())

    assert result.flight_fields["duration_seconds"] is None
    assert any("duration_unavailable" in w for w in result.quality_warnings)
    assert not any(p.field_name == "duration_seconds" for p in result.provenance_records)


def test_normalize_stores_geometry_as_ewkt() -> None:
    result = normalize_flight(_make_parsed(), _make_coverage(), source_file_id=uuid.uuid4())
    assert result.flight_fields["route_geometry"].startswith("SRID=4326;LINESTRING")
    assert result.flight_fields["field_boundary_geometry"].startswith("SRID=4326;POLYGON")


def test_normalize_aggregates_parser_and_coverage_warnings() -> None:
    parsed = _make_parsed(warnings=["application_data_unavailable"])
    coverage = _make_coverage(warnings=["field_area_unavailable: no field boundary geometry"])
    result = normalize_flight(parsed, coverage, source_file_id=uuid.uuid4())

    assert "application_data_unavailable" in result.quality_warnings
    assert "field_area_unavailable: no field boundary geometry" in result.quality_warnings
