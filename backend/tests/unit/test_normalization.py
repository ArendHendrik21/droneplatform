import uuid
from datetime import UTC, datetime

from shapely.geometry import LineString, Polygon

from app.flights.ingestion.models import SourceFormat
from app.flights.normalization.models import DerivationType, FlightType
from app.flights.normalization.service import determine_flight_type, normalize_flight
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
    result = normalize_flight(
        _make_parsed(), _make_coverage(), source_file_id=uuid.uuid4(), flight_type=FlightType.APPLICATION
    )

    assert result.flight_fields["duration_seconds"] == 300.0
    duration_prov = next(p for p in result.provenance_records if p.field_name == "duration_seconds")
    assert duration_prov.derivation_type == DerivationType.CALCULATED
    assert duration_prov.calculation_method == "ended_at - started_at"


def test_normalize_marks_source_extracted_values_as_source() -> None:
    result = normalize_flight(
        _make_parsed(), _make_coverage(), source_file_id=uuid.uuid4(), flight_type=FlightType.APPLICATION
    )

    model_prov = next(p for p in result.provenance_records if p.field_name == "aircraft_model")
    assert model_prov.derivation_type == DerivationType.SOURCE
    assert model_prov.source_field == "DroneModel"


def test_normalize_marks_coverage_values_as_calculated_with_crs() -> None:
    result = normalize_flight(
        _make_parsed(), _make_coverage(), source_file_id=uuid.uuid4(), flight_type=FlightType.APPLICATION
    )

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
        _make_parsed(track_points=points),
        _make_coverage(),
        source_file_id=uuid.uuid4(),
        flight_type=FlightType.APPLICATION,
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
    result = normalize_flight(
        parsed, _make_coverage(), source_file_id=uuid.uuid4(), flight_type=FlightType.APPLICATION
    )

    assert result.flight_fields["duration_seconds"] is None
    assert any("duration_unavailable" in w for w in result.quality_warnings)
    assert not any(p.field_name == "duration_seconds" for p in result.provenance_records)


def test_normalize_stores_geometry_as_ewkt() -> None:
    result = normalize_flight(
        _make_parsed(), _make_coverage(), source_file_id=uuid.uuid4(), flight_type=FlightType.APPLICATION
    )
    assert result.flight_fields["route_geometry"].startswith("SRID=4326;LINESTRING")
    assert result.flight_fields["field_boundary_geometry"].startswith("SRID=4326;POLYGON")


def test_normalize_aggregates_parser_and_coverage_warnings() -> None:
    parsed = _make_parsed(warnings=["application_data_unavailable"])
    coverage = _make_coverage(warnings=["field_area_unavailable: no field boundary geometry"])
    result = normalize_flight(
        parsed, coverage, source_file_id=uuid.uuid4(), flight_type=FlightType.APPLICATION
    )

    assert "application_data_unavailable" in result.quality_warnings
    assert "field_area_unavailable: no field boundary geometry" in result.quality_warnings


# --- flight_type (PROJECT_SPEC.md §3, §9, §11, §24; FLIGHT_DATA_SPEC.md §7) ---


def test_determine_flight_type_defaults_to_application() -> None:
    """Neither DJI nor XAG parser (app.flights.parsers.generic) extracts any
    field that distinguishes reconnaissance from application - this is the
    PROJECT_SPEC.md §24 MVP fallback, not a guess. See
    determine_flight_type's own docstring for the full reasoning; this test
    exists so that reasoning cannot silently go stale if the function's
    behavior ever changes without updating it.
    """
    assert determine_flight_type(_make_parsed()) == FlightType.APPLICATION
    # Not sensitive to what the parser actually produced - confirms this is
    # a fixed MVP policy today, not a heuristic reading parsed's fields.
    assert determine_flight_type(_make_parsed(task_type="Something else entirely")) == (
        FlightType.APPLICATION
    )


def test_normalize_application_flight_keeps_application_data_unavailable_warning() -> None:
    parsed = _make_parsed(application_product=None, warnings=["application_data_unavailable"])
    result = normalize_flight(
        parsed, _make_coverage(), source_file_id=uuid.uuid4(), flight_type=FlightType.APPLICATION
    )
    assert "application_data_unavailable" in result.quality_warnings


def test_normalize_application_flight_keeps_coverage_unavailable_warning() -> None:
    parsed = _make_parsed()
    coverage = _make_coverage(
        covered_area_m2=None,
        coverage_percentage=None,
        uncovered_area_m2=None,
        warnings=["coverage_unavailable: application/swath width not present in source data"],
    )
    result = normalize_flight(
        parsed, coverage, source_file_id=uuid.uuid4(), flight_type=FlightType.APPLICATION
    )
    assert any(w.startswith("coverage_unavailable:") for w in result.quality_warnings)


def test_normalize_reconnaissance_flight_suppresses_application_data_unavailable_warning() -> None:
    # FLIGHT_DATA_SPEC.md §14: "application data unavailable (application
    # flights only)" - a reconnaissance flight never has application data,
    # so the parser's warning for that must not surface as a quality issue.
    parsed = _make_parsed(application_product=None, warnings=["application_data_unavailable"])
    result = normalize_flight(
        parsed, _make_coverage(), source_file_id=uuid.uuid4(), flight_type=FlightType.RECONNAISSANCE
    )
    assert "application_data_unavailable" not in result.quality_warnings


def test_normalize_reconnaissance_flight_suppresses_coverage_unavailable_warnings() -> None:
    # FLIGHT_DATA_SPEC.md §12: "Coverage applies to application flights
    # only ... a missing coverage result on a reconnaissance flight is
    # expected, not a quality warning."
    parsed = _make_parsed()
    coverage = _make_coverage(
        covered_area_m2=None,
        coverage_percentage=None,
        uncovered_area_m2=None,
        warnings=[
            "coverage_unavailable: no route geometry",
            "coverage_unavailable: application/swath width not present in source data",
        ],
    )
    result = normalize_flight(
        parsed, coverage, source_file_id=uuid.uuid4(), flight_type=FlightType.RECONNAISSANCE
    )
    assert not any(w.startswith("coverage_unavailable:") for w in result.quality_warnings)


def test_normalize_reconnaissance_flight_keeps_unrelated_warnings() -> None:
    # Only application/coverage-specific warnings are type-gated
    # (FLIGHT_DATA_SPEC.md §14) - route/field-boundary/timestamp warnings
    # apply to both flight types and must not be silently dropped.
    parsed = _make_parsed(
        route_geometry=None,
        field_boundary_geometry=None,
        warnings=["route_missing", "field_boundary_missing", "application_data_unavailable"],
    )
    coverage = _make_coverage(
        field_area_m2=None,
        covered_area_m2=None,
        coverage_percentage=None,
        uncovered_area_m2=None,
        warnings=["field_area_unavailable: no field boundary geometry"],
    )
    result = normalize_flight(
        parsed, coverage, source_file_id=uuid.uuid4(), flight_type=FlightType.RECONNAISSANCE
    )
    assert "route_missing" in result.quality_warnings
    assert "field_boundary_missing" in result.quality_warnings
    assert "field_area_unavailable: no field boundary geometry" in result.quality_warnings
    assert "application_data_unavailable" not in result.quality_warnings


def test_normalize_reconnaissance_flight_never_carries_application_or_coverage_fields() -> None:
    # FLIGHT_DATA_SPEC.md §7: "reconnaissance flights are not expected to
    # carry application or coverage data at all" - forced None regardless of
    # what the parser/coverage step happened to produce (defensive: a real
    # parser never populates these for a reconnaissance flight today, but
    # the guarantee must hold even if one someday tried to).
    parsed = _make_parsed(
        application_product="Herbicide XYZ",
        application_volume_liters=50.0,
    )
    coverage = _make_coverage()  # has covered_area_m2/coverage_percentage/uncovered_area_m2
    result = normalize_flight(
        parsed, coverage, source_file_id=uuid.uuid4(), flight_type=FlightType.RECONNAISSANCE
    )

    assert result.flight_fields["flight_type"] == FlightType.RECONNAISSANCE
    assert result.flight_fields["application_product"] is None
    assert result.flight_fields["application_volume_liters"] is None
    assert result.flight_fields["covered_area_m2"] is None
    assert result.flight_fields["coverage_percentage"] is None
    assert result.flight_fields["uncovered_area_m2"] is None
    assert result.flight_fields["coverage_geometry"] is None
    assert result.flight_fields["analysis_algorithm_version"] is None
    # field_area_m2 is NOT application/coverage-specific (PROJECT_SPEC.md
    # §10 lists "area" for both flight types) - it must survive untouched.
    assert result.flight_fields["field_area_m2"] == 10_000.0


def test_normalize_application_flight_sets_flight_type_field() -> None:
    result = normalize_flight(
        _make_parsed(), _make_coverage(), source_file_id=uuid.uuid4(), flight_type=FlightType.APPLICATION
    )
    assert result.flight_fields["flight_type"] == FlightType.APPLICATION
