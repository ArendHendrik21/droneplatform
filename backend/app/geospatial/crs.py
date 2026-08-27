"""Coordinate reference system helpers (ARCHITECTURE.md §15, FLIGHT_DATA_SPEC.md §10).

Storage CRS is always WGS84 (EPSG:4326). Calculations that need planar accuracy
(area, distance, buffers) reproject into the UTM zone matching the geometry's
own centroid - never treat lat/long degrees as metres.
"""

from pyproj import Transformer
from shapely.geometry.base import BaseGeometry
from shapely.ops import transform

WGS84_EPSG = 4326


def utm_epsg_for_point(longitude: float, latitude: float) -> int:
    """Return the EPSG code of the UTM zone containing the given WGS84 point.

    EPSG:326xx for the northern hemisphere, EPSG:327xx for the southern
    (ARCHITECTURE.md §15).
    """
    zone = int((longitude + 180) // 6) % 60 + 1
    base = 32600 if latitude >= 0 else 32700
    return base + zone


def select_calculation_crs(geometry_wgs84: BaseGeometry) -> int:
    """Pick the UTM zone for a geometry based on its centroid."""
    centroid = geometry_wgs84.centroid
    return utm_epsg_for_point(centroid.x, centroid.y)


def reproject(geometry_wgs84: BaseGeometry, to_epsg: int) -> BaseGeometry:
    if to_epsg == WGS84_EPSG:
        return geometry_wgs84
    transformer = Transformer.from_crs(f"EPSG:{WGS84_EPSG}", f"EPSG:{to_epsg}", always_xy=True)
    return transform(transformer.transform, geometry_wgs84)


def reproject_to_wgs84(geometry: BaseGeometry, from_epsg: int) -> BaseGeometry:
    if from_epsg == WGS84_EPSG:
        return geometry
    transformer = Transformer.from_crs(f"EPSG:{from_epsg}", f"EPSG:{WGS84_EPSG}", always_xy=True)
    return transform(transformer.transform, geometry)


def project_for_calculation(geometry_wgs84: BaseGeometry) -> tuple[BaseGeometry, int]:
    """Reproject a WGS84 geometry into its appropriate UTM zone for area/distance
    calculations. Returns (projected_geometry, epsg_code) - the epsg_code is
    recorded as calculation_crs in provenance (FLIGHT_DATA_SPEC.md §15).
    """
    epsg = select_calculation_crs(geometry_wgs84)
    return reproject(geometry_wgs84, epsg), epsg
