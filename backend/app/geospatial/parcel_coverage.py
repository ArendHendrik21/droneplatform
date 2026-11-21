"""Parcel coverage: does the job's work match the registered parcel?
(docs/adr/0006-parcel-coverage.md)

Compares the calculated coverage of a job's application flights with the
current boundary of the job's Property. Answers the questions a grower or
an inspector asks of a spraying job:

- how much of the parcel was covered, and where was it missed;
- how much was sprayed outside the parcel;
- how much of the parcel was sprayed more than once (dose risk).

Pure geometry, no database: the caller passes WGS84 shapes, everything is
calculated in the parcel's UTM zone (app.geospatial.crs), and the result is
recomputed on request rather than stored - it is fully determined by the
stored flights and the pinned boundary version.

Calculated, not measured: a flight's coverage is its route buffered by the
source-reported swath width (app.geospatial.coverage). Where a flight's
coverage was clipped to its own source boundary (XAG files carry one),
spraying beyond that boundary is invisible here; the result says so.
"""

import uuid
from dataclasses import dataclass, field

from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from app.geospatial.crs import project_for_calculation, reproject, reproject_to_wgs84

ALGORITHM_VERSION = 1

# Parts smaller than this are dropped from the map geometries only (GPS
# jitter and buffer seams produce many square-centimetre slivers); every area
# figure is computed before this filter.
MAP_SLIVER_M2 = 1.0


@dataclass(slots=True)
class FlightCoverageInput:
    flight_id: uuid.UUID
    coverage_wgs84: BaseGeometry | None
    clipped_to_source_boundary: bool = False


@dataclass(slots=True)
class FlightParcelContribution:
    flight_id: uuid.UUID
    inside_m2: float
    outside_m2: float


@dataclass(slots=True)
class ParcelCoverageResult:
    parcel_area_m2: float
    covered_m2: float
    coverage_percentage: float
    uncovered_m2: float
    sprayed_outside_m2: float
    overlap_m2: float
    calculation_crs: str
    algorithm_version: int = ALGORITHM_VERSION
    per_flight: list[FlightParcelContribution] = field(default_factory=list)
    flights_without_coverage: list[uuid.UUID] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    # WGS84, for the map; slivers under MAP_SLIVER_M2 removed.
    covered_geometry: BaseGeometry | None = None
    uncovered_geometry: BaseGeometry | None = None
    outside_geometry: BaseGeometry | None = None


def _polygons_only(geometry: BaseGeometry) -> BaseGeometry:
    """Intersections can return lines or points along shared edges; only
    the areal parts count."""
    if geometry.is_empty:
        return MultiPolygon()
    if isinstance(geometry, Polygon | MultiPolygon):
        return geometry
    parts = [g for g in getattr(geometry, "geoms", []) if isinstance(g, Polygon | MultiPolygon)]
    return unary_union(parts) if parts else MultiPolygon()


def _for_map(geometry_m: BaseGeometry, epsg: int) -> BaseGeometry | None:
    geometry_m = _polygons_only(geometry_m)
    parts = [p for p in getattr(geometry_m, "geoms", [geometry_m]) if p.area >= MAP_SLIVER_M2]
    if not parts:
        return None
    return reproject_to_wgs84(MultiPolygon(parts) if len(parts) > 1 else parts[0], epsg)


def analyze_parcel_coverage(
    *, parcel_wgs84: BaseGeometry, flights: list[FlightCoverageInput]
) -> ParcelCoverageResult:
    parcel_m, epsg = project_for_calculation(parcel_wgs84)
    parcel_m = parcel_m.buffer(0)

    per_flight: list[FlightParcelContribution] = []
    inside_parts: list[BaseGeometry] = []
    outside_parts: list[BaseGeometry] = []
    without: list[uuid.UUID] = []
    warnings: list[str] = []

    for flight in flights:
        if flight.coverage_wgs84 is None or flight.coverage_wgs84.is_empty:
            without.append(flight.flight_id)
            continue
        coverage_m = reproject(flight.coverage_wgs84, epsg).buffer(0)
        inside = _polygons_only(coverage_m.intersection(parcel_m))
        outside = _polygons_only(coverage_m.difference(parcel_m))
        inside_parts.append(inside)
        outside_parts.append(outside)
        per_flight.append(
            FlightParcelContribution(
                flight_id=flight.flight_id, inside_m2=inside.area, outside_m2=outside.area
            )
        )
        if flight.clipped_to_source_boundary and "outside_spraying_partly_invisible" not in warnings:
            warnings.append("outside_spraying_partly_invisible")

    covered_m = _polygons_only(unary_union(inside_parts)) if inside_parts else MultiPolygon()
    outside_m = _polygons_only(unary_union(outside_parts)) if outside_parts else MultiPolygon()
    uncovered_m = _polygons_only(parcel_m.difference(covered_m)) if inside_parts else parcel_m

    parcel_area = parcel_m.area
    covered = covered_m.area
    overlap = max(0.0, sum(c.inside_m2 for c in per_flight) - covered)

    if without:
        warnings.append("flights_without_coverage")
    if not per_flight:
        warnings.append("no_flight_coverage")

    return ParcelCoverageResult(
        parcel_area_m2=parcel_area,
        covered_m2=covered,
        coverage_percentage=min(100.0, covered / parcel_area * 100) if parcel_area else 0.0,
        uncovered_m2=max(0.0, parcel_area - covered),
        sprayed_outside_m2=outside_m.area,
        overlap_m2=overlap,
        calculation_crs=f"EPSG:{epsg}",
        per_flight=per_flight,
        flights_without_coverage=without,
        warnings=warnings,
        covered_geometry=_for_map(covered_m, epsg),
        uncovered_geometry=_for_map(uncovered_m, epsg),
        outside_geometry=_for_map(outside_m, epsg),
    )
