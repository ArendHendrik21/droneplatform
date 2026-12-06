"""Synthetic spray flights over real parcel boundaries (demo and test data).

Turns a parcel polygon into a plausible spraying job - one perimeter pass,
then back-and-forth lines at the route spacing - split into tank-sized
flights, and writes it in exactly the two vendor formats verified from real
exports (docs/research/dji-agras-bronformaten.md §2.2, §5a, §5b):

- DJI Agras Management Platform (AGMS): one KML per flight, no namespace,
  ExtendedData keys with spaces, Flight Time in ms, Spray amount in mL, the
  date only in the file name "<Aircraft Name>_<YYYYMMDDhhmmss>_R<id>.kml".
- XAG: one KML per field with the whole job as one LineString plus the field
  boundary as a Polygon, lower-case keys with units in brackets.

Everything generated is marked as synthetic three ways - an XML comment at
the top of the file, "SYNTH" in the aircraft name and serial, and a pilot
name that says so - so a generated file can never pass for a real flight.

What this is good for: showing the platform on a recognisable Dutch parcel,
and regression-testing import and coverage on geometry we control. What it
is not: evidence about real formats. Nothing here replaces a real export.

Parcels come from any GeoJSON (Polygon/MultiPolygon, Feature or
FeatureCollection), typically BRP Gewaspercelen from PDOK (public domain);
fetch_brp_parcels() downloads them for a bounding box.
"""

from __future__ import annotations

import json
import math
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from shapely.affinity import rotate
from shapely.geometry import LineString, MultiPolygon, Point, Polygon, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import substring

from app.geospatial.crs import project_for_calculation, reproject_to_wgs84

GENERATOR_VERSION = 1
SYNTHETIC_MARKER = (
    "SYNTHETISCH - gegenereerd door backend/scripts/synthetic_flights.py "
    f"(versie {GENERATOR_VERSION}); geen echte vlucht"
)
SYNTHETIC_AIRCRAFT_NAME = "SYNTH Agras T50"
SYNTHETIC_SERIAL = "SYNTH0000000000000T5"
# The XAG file must not say "Agras": the DJI parser detects on that word.
SYNTHETIC_XAG_AIRCRAFT_NAME = "SYNTH XAG P100"
SYNTHETIC_XAG_SERIAL = "SYNTH00000000000P100"
SYNTHETIC_PILOT = "Synthetische piloot"

ACRE_M2 = 4046.8564224
PDOK_BRP_ITEMS_URL = "https://api.pdok.nl/rvo/gewaspercelen/ogc/v1/collections/brpgewas/items"


@dataclass(frozen=True, slots=True)
class SprayPlan:
    """The settings of one spraying job, in the units an operator uses."""

    route_spacing_m: float = 7.0
    speed_m_s: float = 6.0
    height_m: float = 3.0
    dose_l_per_ha: float = 20.0
    tank_l: float = 40.0
    turn_seconds: float = 4.0
    takeoff_landing_seconds: float = 40.0
    refill_minutes: float = 5.0
    point_spacing_m: float = 8.0
    gps_noise_m: float = 0.15


@dataclass(slots=True)
class SyntheticFlight:
    index: int
    started_at: datetime  # timezone-aware
    route_wgs84: LineString
    sprayed_length_m: float
    route_length_m: float
    flight_time_s: float
    spray_amount_ml: float
    sprayed_area_m2: float


@dataclass(slots=True)
class SyntheticJob:
    parcel_wgs84: Polygon
    parcel_area_m2: float
    calculation_crs: str
    plan: SprayPlan
    flights: list[SyntheticFlight] = field(default_factory=list)

    @property
    def total_spray_ml(self) -> float:
        return sum(f.spray_amount_ml for f in self.flights)

    @property
    def total_flight_time_s(self) -> float:
        return sum(f.flight_time_s for f in self.flights)


class SyntheticFlightError(ValueError):
    pass


# --------------------------------------------------------------------------
# Parcels
# --------------------------------------------------------------------------


def parcels_from_geojson(data: dict[str, Any]) -> list[tuple[Polygon, dict[str, Any]]]:
    """(polygon, properties) per parcel. A MultiPolygon parcel contributes its
    largest member: a spraying job covers one contiguous field."""
    if data.get("type") == "FeatureCollection":
        features = data.get("features") or []
    elif data.get("type") == "Feature":
        features = [data]
    else:
        features = [{"type": "Feature", "geometry": data, "properties": {}}]

    parcels: list[tuple[Polygon, dict[str, Any]]] = []
    for feature in features:
        geometry = shape(feature["geometry"])
        if isinstance(geometry, MultiPolygon):
            geometry = max(geometry.geoms, key=lambda g: g.area)
        if not isinstance(geometry, Polygon) or geometry.is_empty or not geometry.is_valid:
            continue
        parcels.append((geometry, dict(feature.get("properties") or {})))
    return parcels


def fetch_brp_parcels(
    bbox: tuple[float, float, float, float],
    *,
    category: str | None = "Bouwland",
    min_area_ha: float = 1.0,
    limit: int = 20,
    client: Any = None,
) -> dict[str, Any]:
    """BRP Gewaspercelen in a WGS84 bounding box (minlon, minlat, maxlon,
    maxlat) from the PDOK OGC API, as a GeoJSON FeatureCollection.

    `category` filters on the BRP "category" property ("Bouwland",
    "Grasland", ...; None keeps all but landscape elements). Data: RVO via
    PDOK, public domain. `client` is an httpx.Client-like object (tests).
    """
    import httpx

    owns_client = client is None
    client = client or httpx.Client(timeout=30.0)
    params: dict[str, Any] | None = {
        "f": "json",
        "bbox": ",".join(f"{v:.6f}" for v in bbox),
        "limit": min(max(limit * 5, 50), 1000),
    }
    url: str | None = PDOK_BRP_ITEMS_URL
    selected: list[dict[str, Any]] = []
    try:
        while url and len(selected) < limit:
            response = client.get(url, params=params)
            response.raise_for_status()
            page = response.json()
            for feature in page.get("features") or []:
                props = feature.get("properties") or {}
                feature_category = props.get("category")
                if feature_category == "Landschapselement":
                    continue
                if category is not None and feature_category != category:
                    continue
                polygon_list = parcels_from_geojson(feature)
                if not polygon_list:
                    continue
                projected, _ = project_for_calculation(polygon_list[0][0])
                if projected.area < min_area_ha * 10_000:
                    continue
                selected.append(feature)
                if len(selected) >= limit:
                    break
            url = next(
                (link.get("href") for link in page.get("links") or [] if link.get("rel") == "next"),
                None,
            )
            params = None  # the next link carries its own query string
    finally:
        if owns_client:
            client.close()

    return {
        "type": "FeatureCollection",
        "features": selected,
        "bron": "BRP Gewaspercelen, RVO via PDOK (publiek domein)",
    }


# --------------------------------------------------------------------------
# Route planning (all in the parcel's UTM zone, metres)
# --------------------------------------------------------------------------


def _long_axis_angle_deg(polygon: Polygon) -> float:
    rectangle = polygon.minimum_rotated_rectangle
    coords = list(rectangle.exterior.coords)
    edges = [(coords[i], coords[i + 1]) for i in range(4)]
    (x1, y1), (x2, y2) = max(edges, key=lambda e: math.dist(e[0], e[1]))
    return math.degrees(math.atan2(y2 - y1, x2 - x1))


def _spray_pieces(parcel_m: Polygon, spacing: float) -> list[LineString]:
    """Perimeter pass first, then the sweep lines, in flying order."""
    inner = parcel_m.buffer(-spacing / 2, join_style="mitre")
    if inner.is_empty:
        raise SyntheticFlightError("Perceel is te smal voor de gekozen werkbreedte")
    if isinstance(inner, MultiPolygon):
        inner = max(inner.geoms, key=lambda g: g.area)

    pieces: list[LineString] = [LineString(inner.exterior.coords)]

    angle = _long_axis_angle_deg(parcel_m)
    origin = parcel_m.centroid
    rotated = rotate(inner, -angle, origin=origin)
    minx, miny, maxx, maxy = rotated.bounds
    # The perimeter pass already covers half a swath inside the inner edge.
    y = miny + spacing
    row = 0
    while y < maxy - spacing / 2:
        cut = rotated.intersection(LineString([(minx - 1, y), (maxx + 1, y)]))
        segments = [g for g in getattr(cut, "geoms", [cut]) if isinstance(g, LineString) and g.length > 0]
        segments.sort(key=lambda s: min(s.coords[0][0], s.coords[-1][0]), reverse=bool(row % 2))
        for segment in segments:
            (ax, ay), (bx, by) = segment.coords[0], segment.coords[-1]
            if (ax > bx) != bool(row % 2):
                segment = LineString([(bx, by), (ax, ay)])
            pieces.append(rotate(segment, angle, origin=origin))
        y += spacing
        row += 1
    return pieces


def _split_by_length(pieces: list[LineString], capacity_m: float) -> list[list[LineString]]:
    """Cut the ordered spray pieces into flights of at most capacity_m of
    spraying each (a tank runs dry mid-line; the next flight resumes there)."""
    flights: list[list[LineString]] = [[]]
    remaining = capacity_m
    for piece in pieces:
        start = 0.0
        while start < piece.length - 1e-6:
            take = min(remaining, piece.length - start)
            flights[-1].append(substring(piece, start, start + take))
            start += take
            remaining -= take
            if remaining <= 1e-6:
                flights.append([])
                remaining = capacity_m
    return [f for f in flights if f]


def _densify(line: LineString, step: float) -> list[tuple[float, float]]:
    points: list[tuple[float, float]] = []
    coords = list(line.coords)
    for (x1, y1), (x2, y2) in zip(coords, coords[1:], strict=False):
        length = math.dist((x1, y1), (x2, y2))
        n = max(1, int(length // step))
        for i in range(n):
            t = i / n
            points.append((x1 + (x2 - x1) * t, y1 + (y2 - y1) * t))
    points.append(coords[-1])
    return points


def plan_job(
    parcel_wgs84: Polygon,
    *,
    plan: SprayPlan,
    start: datetime,
    seed: int = 0,
) -> SyntheticJob:
    """Plan a full spraying job over one parcel. `start` must be timezone-aware."""
    if start.tzinfo is None:
        raise SyntheticFlightError("start must be timezone-aware")
    rng = random.Random(seed)
    parcel_m, epsg = project_for_calculation(parcel_wgs84)

    pieces = _spray_pieces(parcel_m, plan.route_spacing_m)
    # Tank capacity in metres of spraying: tank / (dose per m²) / swath.
    capacity_m = plan.tank_l / (plan.dose_l_per_ha / 10_000) / plan.route_spacing_m
    flight_pieces = _split_by_length(pieces, capacity_m)

    # Take off and land on the boundary point nearest the south-west corner
    # of the parcel's bounding box: a fixed, plausible spot at the field edge.
    minx, miny, _, _ = parcel_m.bounds
    home = parcel_m.exterior.interpolate(parcel_m.exterior.project(Point(minx, miny)))

    job = SyntheticJob(
        parcel_wgs84=parcel_wgs84,
        parcel_area_m2=parcel_m.area,
        calculation_crs=f"EPSG:{epsg}",
        plan=plan,
    )
    clock = start
    for index, spray_lines in enumerate(flight_pieces, start=1):
        path: list[tuple[float, float]] = [(home.x, home.y)]
        for line in spray_lines:
            path.extend(_densify(line, plan.point_spacing_m))
        path.append((home.x, home.y))
        noisy = [
            (x + rng.gauss(0, plan.gps_noise_m), y + rng.gauss(0, plan.gps_noise_m)) for x, y in path
        ]
        route_m = LineString(noisy)
        sprayed = sum(line.length for line in spray_lines)
        turns = max(0, len(spray_lines) - 1)
        flight_time = (
            route_m.length / plan.speed_m_s
            + turns * plan.turn_seconds
            + plan.takeoff_landing_seconds
        )
        sprayed_area = sprayed * plan.route_spacing_m
        spray_ml = sprayed_area / 10_000 * plan.dose_l_per_ha * 1000 * rng.uniform(0.98, 1.02)
        job.flights.append(
            SyntheticFlight(
                index=index,
                started_at=clock,
                route_wgs84=reproject_to_wgs84(route_m, epsg),
                sprayed_length_m=sprayed,
                route_length_m=route_m.length,
                flight_time_s=flight_time,
                spray_amount_ml=spray_ml,
                sprayed_area_m2=sprayed_area,
            )
        )
        clock = clock + timedelta(seconds=flight_time, minutes=plan.refill_minutes)
    return job


# --------------------------------------------------------------------------
# Writers
# --------------------------------------------------------------------------


def _fmt(value: float) -> str:
    return repr(float(value))


def _coords_dji(geometry: BaseGeometry) -> str:
    return " ".join(f"{x!r},{y!r},0" for x, y in geometry.coords)


def dji_agms_kml(
    flight: SyntheticFlight,
    plan: SprayPlan,
    *,
    record_id: str,
    task_area_unit: str = "acres",
    aircraft_name: str = SYNTHETIC_AIRCRAFT_NAME,
    serial: str = SYNTHETIC_SERIAL,
    pilot: str = SYNTHETIC_PILOT,
) -> bytes:
    """One flight as an AGMS export. Task Area is written in `task_area_unit`
    ("acres" - the only unit seen in a real export so far - "ha" or "m2");
    the parser keeps it verbatim and never converts it. `aircraft_name`,
    `serial` and `pilot` let a job be flown by several drones (ADR 0018)."""
    divisor = {"acres": ACRE_M2, "ha": 10_000.0, "m2": 1.0}[task_area_unit]
    data = [
        ("Aircraft Name", aircraft_name),
        ("Flight Controller ID", serial),
        ("Pilot Name", pilot),
        ("Flight Time", f" {round(flight.flight_time_s * 1000)}"),
        ("Mode Selection", "Auto"),
        ("Height", _fmt(plan.height_m)),
        ("Route Spacing", _fmt(plan.route_spacing_m)),
        ("Task Flight Speed", _fmt(plan.speed_m_s)),
        ("Task Area", f"{flight.sprayed_area_m2 / divisor:.9f}"),
        ("Spray amount", str(round(flight.spray_amount_ml))),
    ]
    data_xml = "".join(
        f"""
          <Data name="{escape(k)}">
            <value>{escape(v)}</value>
          </Data>"""
        for k, v in data
    )
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!-- {SYNTHETIC_MARKER} -->
<kml>
  <Document>
    <Placemark>
      <name>{record_id}</name>
      <ExtendedData>
        {data_xml}

      </ExtendedData>
      <Style>
        <LineStyle>
          <color>#FF0000FF</color>
          <width>1</width>
          </LineStyle>
      </Style>
      <LineString>
        <coordinates>{_coords_dji(flight.route_wgs84)}</coordinates>
      </LineString>
    </Placemark>
  </Document>
</kml>
""".encode()


def dji_agms_filename(
    flight: SyntheticFlight,
    record_id: str,
    *,
    filename_tz: str,
    aircraft_name: str = SYNTHETIC_AIRCRAFT_NAME,
) -> str:
    stamp = flight.started_at.astimezone(ZoneInfo(filename_tz)).strftime("%Y%m%d%H%M%S")
    return f"{aircraft_name}_{stamp}_{record_id}.kml"


def xag_kml(job: SyntheticJob, *, land_name: str, local_tz: str) -> bytes:
    """The whole job as one XAG field export: the route of all flights as one
    LineString (as in the real file) plus the parcel boundary as a Polygon."""
    plan = job.plan
    first = job.flights[0]
    route = [c for f in job.flights for c in f.route_wgs84.coords]
    sprayed_area = sum(f.sprayed_area_m2 for f in job.flights)
    total_ml = job.total_spray_ml
    dosage_ml_per_m2 = total_ml / sprayed_area if sprayed_area else 0.0
    work_time = first.started_at.astimezone(ZoneInfo(local_tz)).strftime("%Y-%m-%d %H:%M:%S")
    data = [
        ("aircraft name", SYNTHETIC_XAG_AIRCRAFT_NAME),
        ("serial number", SYNTHETIC_XAG_SERIAL),
        ("user name", "SYNTH****0000"),
        ("work time", work_time),
        ("work duration", f"{job.total_flight_time_s:.2f}(s)"),
        ("work model", "automatic"),
        ("work height", f"{plan.height_m:.2f}(m)"),
        ("spray width", f"{plan.route_spacing_m:.1f}(m)"),
        ("speed", f"{plan.speed_m_s:.1f}(m/s)"),
        ("work area", f"{sprayed_area:.2f}(㎡)"),
        ("dosage", f"{dosage_ml_per_m2:.2f}(ml/㎡)"),
        ("total dosage", f"{total_ml!r}(ml)"),
        ("land name", land_name),
        ("flight number", str(len(job.flights))),
    ]
    data_xml = "\n".join(
        f'  <Data name="{escape(k)}"><value>{escape(v)}</value></Data>' for k, v in data
    )
    route_xml = "\n".join(f"{x:.7f},{y:.7f}" for x, y in route)
    ring_xml = "\n".join(f"{x:.7f},{y:.7f}" for x, y in job.parcel_wgs84.exterior.coords)
    name = first.started_at.astimezone(ZoneInfo(local_tz)).strftime("%m/%d")
    return f"""<!-- {SYNTHETIC_MARKER} -->
<kml xmlns="http://www.opengis.net/kml/2.2"><Document>
    <Style id="polyStyle">
      <LineStyle>
        <color>ff83ca05</color>
        <width>2</width>
      </LineStyle>
      <PolyStyle>
        <color>3305CA83</color>
      </PolyStyle>
    </Style>

<Placemark>
<name>{escape(name)}</name><ExtendedData>
{data_xml}</ExtendedData>
  <LineString><coordinates>{route_xml}</coordinates></LineString></Placemark>
<Placemark>


    <styleUrl>#polyStyle</styleUrl>
  <Polygon>
<outerBoundaryIs>
  <LinearRing><coordinates>{ring_xml}</coordinates></LinearRing></outerBoundaryIs></Polygon></Placemark></Document></kml>""".encode()


def manifest(job: SyntheticJob, files: list[str], parcel_properties: dict[str, Any]) -> dict[str, Any]:
    """What was generated and with which settings - the ground truth a test or
    a demo can compare the platform's results against."""
    return {
        "synthetic": True,
        "generator_version": GENERATOR_VERSION,
        "parcel_area_m2": round(job.parcel_area_m2, 1),
        "calculation_crs": job.calculation_crs,
        "parcel_properties": parcel_properties,
        "plan": {
            "route_spacing_m": job.plan.route_spacing_m,
            "speed_m_s": job.plan.speed_m_s,
            "dose_l_per_ha": job.plan.dose_l_per_ha,
            "tank_l": job.plan.tank_l,
        },
        "flights": [
            {
                "index": f.index,
                "started_at_utc": f.started_at.astimezone(ZoneInfo("UTC")).isoformat(),
                "flight_time_s": round(f.flight_time_s, 1),
                "spray_amount_l": round(f.spray_amount_ml / 1000, 3),
                "sprayed_area_m2": round(f.sprayed_area_m2, 1),
            }
            for f in job.flights
        ],
        "total_spray_l": round(job.total_spray_ml / 1000, 3),
        "files": files,
    }


def dump_manifest(data: dict[str, Any]) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False)
