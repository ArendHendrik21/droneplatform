"""app.geospatial.parcel_coverage: inside/outside/overlap on known shapes."""

import uuid

import pytest
from shapely.geometry import Polygon, box

from app.geospatial.crs import reproject, reproject_to_wgs84, utm_epsg_for_point
from app.geospatial.parcel_coverage import FlightCoverageInput, analyze_parcel_coverage

LON, LAT = 5.735, 52.548
EPSG = utm_epsg_for_point(LON, LAT)
_ORIGIN = reproject(Polygon([(LON, LAT), (LON + 1e-6, LAT), (LON, LAT + 1e-6)]), EPSG).exterior.coords[0]


def _wgs84_box(x0: float, y0: float, x1: float, y1: float):
    """A box in metres relative to a fixed point near Dronten, as WGS84."""
    ox, oy = _ORIGIN
    return reproject_to_wgs84(box(ox + x0, oy + y0, ox + x1, oy + y1), EPSG)


PARCEL = _wgs84_box(0, 0, 100, 100)  # 1 ha


def test_full_coverage_by_two_flights_without_overlap():
    result = analyze_parcel_coverage(
        parcel_wgs84=PARCEL,
        flights=[
            FlightCoverageInput(uuid.uuid4(), _wgs84_box(0, 0, 100, 50)),
            FlightCoverageInput(uuid.uuid4(), _wgs84_box(0, 50, 100, 100)),
        ],
    )
    assert result.parcel_area_m2 == pytest.approx(10_000, rel=1e-3)
    assert result.coverage_percentage == pytest.approx(100, abs=0.05)
    assert result.sprayed_outside_m2 == pytest.approx(0, abs=0.5)
    assert result.overlap_m2 == pytest.approx(0, abs=0.5)
    assert result.uncovered_geometry is None
    assert result.warnings == []


def test_gap_outside_and_overlap_are_separated():
    a, b = uuid.uuid4(), uuid.uuid4()
    result = analyze_parcel_coverage(
        parcel_wgs84=PARCEL,
        flights=[
            # 0-60 m wide strip, sticking out 20 m to the west: 20x100 outside.
            FlightCoverageInput(a, _wgs84_box(-20, 0, 60, 100)),
            # 50-80 m: 10 m overlap with the first, leaves 80-100 uncovered.
            FlightCoverageInput(b, _wgs84_box(50, 0, 80, 100)),
        ],
    )
    assert result.covered_m2 == pytest.approx(8_000, rel=1e-3)
    assert result.coverage_percentage == pytest.approx(80, abs=0.1)
    assert result.uncovered_m2 == pytest.approx(2_000, rel=1e-3)
    assert result.sprayed_outside_m2 == pytest.approx(2_000, rel=1e-3)
    assert result.overlap_m2 == pytest.approx(1_000, rel=1e-2)
    by_id = {c.flight_id: c for c in result.per_flight}
    assert by_id[a].inside_m2 == pytest.approx(6_000, rel=1e-3)
    assert by_id[a].outside_m2 == pytest.approx(2_000, rel=1e-3)
    assert by_id[b].outside_m2 == pytest.approx(0, abs=0.5)
    assert result.uncovered_geometry is not None and result.outside_geometry is not None


def test_flights_without_coverage_are_listed_not_guessed():
    missing = uuid.uuid4()
    result = analyze_parcel_coverage(
        parcel_wgs84=PARCEL, flights=[FlightCoverageInput(missing, None)]
    )
    assert result.flights_without_coverage == [missing]
    assert result.covered_m2 == 0
    assert result.uncovered_m2 == pytest.approx(10_000, rel=1e-3)
    assert set(result.warnings) == {"flights_without_coverage", "no_flight_coverage"}


def test_clipped_source_coverage_is_flagged():
    result = analyze_parcel_coverage(
        parcel_wgs84=PARCEL,
        flights=[FlightCoverageInput(uuid.uuid4(), _wgs84_box(0, 0, 100, 100), True)],
    )
    assert "outside_spraying_partly_invisible" in result.warnings
