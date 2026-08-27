import pytest
from shapely.geometry import Point

from app.geospatial.crs import (
    project_for_calculation,
    reproject,
    reproject_to_wgs84,
    select_calculation_crs,
    utm_epsg_for_point,
)


def test_utm_zone_netherlands_is_31n() -> None:
    # Amsterdam: known to fall in UTM zone 31N (EPSG:32631).
    assert utm_epsg_for_point(4.895, 52.370) == 32631


def test_utm_zone_sydney_is_56s() -> None:
    # Sydney: known to fall in UTM zone 56S (EPSG:32756).
    assert utm_epsg_for_point(151.2093, -33.8688) == 32756


def test_utm_zone_greenwich_meridian_boundary() -> None:
    # Longitude 0 sits in zone 31 (0-6E), not zone 30.
    assert utm_epsg_for_point(0.5, 51.5) == 32631


def test_select_calculation_crs_uses_centroid() -> None:
    point = Point(4.895, 52.370)
    assert select_calculation_crs(point) == 32631


def test_reproject_round_trip_preserves_coordinates_within_tolerance() -> None:
    original = Point(4.895, 52.370)
    projected, epsg = project_for_calculation(original)
    assert epsg == 32631

    back = reproject_to_wgs84(projected, epsg)
    assert back.x == pytest.approx(original.x, abs=1e-6)
    assert back.y == pytest.approx(original.y, abs=1e-6)


def test_reproject_noop_when_already_target_crs() -> None:
    point = Point(4.895, 52.370)
    assert reproject(point, 4326) is point
