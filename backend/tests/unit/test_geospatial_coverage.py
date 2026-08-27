import pytest
from shapely.geometry import LineString, Polygon

from app.geospatial.coverage import analyze_coverage
from app.geospatial.crs import reproject_to_wgs84

UTM_31N = 32631
CENTER_EASTING, CENTER_NORTHING = 620000.0, 5_800_000.0  # arbitrary valid point near NL in UTM31N


def _square_wgs84(side_m: float) -> object:
    half = side_m / 2
    cx, cy = CENTER_EASTING, CENTER_NORTHING
    square_utm = Polygon(
        [(cx - half, cy - half), (cx + half, cy - half), (cx + half, cy + half), (cx - half, cy + half)]
    )
    return reproject_to_wgs84(square_utm, UTM_31N)


def _center_line_wgs84(length_m: float) -> object:
    half = length_m / 2
    cx, cy = CENTER_EASTING, CENTER_NORTHING
    line_utm = LineString([(cx - half, cy), (cx + half, cy)])
    return reproject_to_wgs84(line_utm, UTM_31N)


def test_field_area_available_from_boundary_alone() -> None:
    field = _square_wgs84(100.0)
    result = analyze_coverage(
        route_geometry_wgs84=None, field_boundary_geometry_wgs84=field, swath_width_m=None
    )

    assert result.field_area_m2 == pytest.approx(10_000.0, rel=0.01)
    assert result.covered_area_m2 is None
    assert result.coverage_percentage is None


def test_covered_area_and_percentage_with_full_coverage_swath() -> None:
    field = _square_wgs84(100.0)
    route = _center_line_wgs84(100.0)

    result = analyze_coverage(
        route_geometry_wgs84=route, field_boundary_geometry_wgs84=field, swath_width_m=100.0
    )

    assert result.field_area_m2 == pytest.approx(10_000.0, rel=0.01)
    assert result.covered_area_m2 == pytest.approx(10_000.0, rel=0.02)
    assert result.coverage_percentage == pytest.approx(100.0, abs=1.0)
    assert result.uncovered_area_m2 == pytest.approx(0.0, abs=100.0)
    assert result.calculation_crs == "EPSG:32631"
    assert result.coverage_geometry is not None


def test_partial_coverage_swath_yields_partial_percentage() -> None:
    field = _square_wgs84(100.0)
    route = _center_line_wgs84(100.0)

    # A narrow swath covers a strip, not the whole field.
    result = analyze_coverage(
        route_geometry_wgs84=route, field_boundary_geometry_wgs84=field, swath_width_m=20.0
    )

    assert result.covered_area_m2 == pytest.approx(2_000.0, rel=0.05)
    assert result.coverage_percentage == pytest.approx(20.0, abs=1.0)
    assert 0 < result.coverage_percentage < 100


def test_coverage_unavailable_without_swath_width_is_not_invented() -> None:
    field = _square_wgs84(100.0)
    route = _center_line_wgs84(100.0)

    result = analyze_coverage(
        route_geometry_wgs84=route, field_boundary_geometry_wgs84=field, swath_width_m=None
    )

    assert result.covered_area_m2 is None
    assert result.coverage_percentage is None
    assert any("swath" in w for w in result.warnings)
    # Field area is still reported - it does not depend on swath width.
    assert result.field_area_m2 == pytest.approx(10_000.0, rel=0.01)


def test_coverage_unavailable_without_any_geometry() -> None:
    result = analyze_coverage(
        route_geometry_wgs84=None, field_boundary_geometry_wgs84=None, swath_width_m=10.0
    )

    assert result.field_area_m2 is None
    assert result.covered_area_m2 is None
    assert result.coverage_percentage is None
    assert result.warnings


def test_coverage_without_field_boundary_still_reports_covered_area() -> None:
    route = _center_line_wgs84(100.0)
    result = analyze_coverage(
        route_geometry_wgs84=route, field_boundary_geometry_wgs84=None, swath_width_m=10.0
    )

    assert result.field_area_m2 is None
    assert result.covered_area_m2 == pytest.approx(1_000.0, rel=0.02)
    # Percentage needs a field area denominator - must stay unavailable, not 0 or wrong.
    assert result.coverage_percentage is None
    assert any("field_area_unavailable" in w for w in result.warnings)
    assert any("coverage_percentage_unavailable" in w for w in result.warnings)
