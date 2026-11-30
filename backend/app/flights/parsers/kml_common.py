"""Shared standard-KML helpers used by every manufacturer adapter. KML is an
open OGC standard (namespace http://www.opengis.net/kml/2.2, with a common
"gx" extension namespace for tracks); manufacturer differences live in
ExtendedData field names and source-specific structures, handled per-adapter.
"""

from datetime import UTC, datetime
from xml.etree.ElementTree import Element

from shapely.geometry import LineString, MultiLineString, MultiPolygon, Polygon

from app.flights.parsers.base import TrackPoint

KML_NS = "http://www.opengis.net/kml/2.2"
GX_NS = "http://www.google.com/kml/ext/2.2"

NS = {"kml": KML_NS, "gx": GX_NS}


def ensure_kml_namespace(root: Element) -> Element:
    """Put un-namespaced elements into the KML namespace, in place.

    Real DJI Agras Management Platform exports start with a bare `<kml>`,
    without the OGC namespace declaration (verified against the AcreConnect
    demo set, docs/research/dji-agras-bronformaten.md §2.2). Every lookup here
    is namespace-qualified, so without this such a file has no Placemarks at
    all. Elements that already carry a namespace (kml or gx) are untouched.
    """
    for element in root.iter():
        if isinstance(element.tag, str) and not element.tag.startswith("{"):
            element.tag = f"{{{KML_NS}}}{element.tag}"
    return root


def findall(el: Element, path: str) -> list[Element]:
    return el.findall(path, NS)


def find(el: Element, path: str) -> Element | None:
    return el.find(path, NS)


def text_of(el: Element | None) -> str | None:
    if el is None or el.text is None:
        return None
    value = el.text.strip()
    return value or None


def parse_coordinates(text: str) -> list[tuple[float, float]]:
    """Parse a KML <coordinates> text block: whitespace-separated
    "lon,lat[,alt]" tuples. Altitude is ignored for 2D route geometry.
    """
    points: list[tuple[float, float]] = []
    for token in text.split():
        parts = token.split(",")
        if len(parts) < 2:
            continue
        lon, lat = float(parts[0]), float(parts[1])
        points.append((lon, lat))
    return points


def extract_linestrings(placemark: Element) -> list[LineString]:
    lines: list[LineString] = []
    for ls in findall(placemark, ".//kml:LineString"):
        coords_el = find(ls, "kml:coordinates")
        coords = text_of(coords_el)
        if coords:
            points = parse_coordinates(coords)
            if len(points) >= 2:
                lines.append(LineString(points))
    # gx:Track - a common export shape for actual flown telemetry, distinct
    # from a planned-route LineString (FLIGHT_DATA_SPEC.md §11).
    for track in findall(placemark, ".//gx:Track"):
        points = []
        for coord_el in findall(track, "gx:coord"):
            value = text_of(coord_el)
            if not value:
                continue
            parts = value.split()
            if len(parts) >= 2:
                points.append((float(parts[0]), float(parts[1])))
        if len(points) >= 2:
            lines.append(LineString(points))
    return lines


def extract_track_timestamps(placemark: Element) -> list[datetime]:
    timestamps: list[datetime] = []
    for track in findall(placemark, ".//gx:Track"):
        for when_el in findall(track, "kml:when"):
            value = text_of(when_el)
            if value:
                parsed = parse_kml_timestamp(value)
                if parsed:
                    timestamps.append(parsed)
    return timestamps


def extract_track_points(placemark: Element) -> list[TrackPoint]:
    """Verified as-flown observations from every gx:Track in this placemark:
    position + recorded timestamp, with altitude when the coord triple
    includes it. <when> and <gx:coord> are matched up by their respective
    order within the track (not by document interleaving position), per the
    gx:Track structure - a count mismatch (malformed source) truncates to
    the shorter list rather than guessing a pairing or raising.
    """
    points: list[TrackPoint] = []
    for track in findall(placemark, ".//gx:Track"):
        whens = [parse_kml_timestamp(text_of(el) or "") for el in findall(track, "kml:when")]
        coords = findall(track, "gx:coord")
        for when, coord_el in zip(whens, coords, strict=False):
            if when is None:
                continue
            value = text_of(coord_el)
            if not value:
                continue
            parts = value.split()
            if len(parts) < 2:
                continue
            altitude_m = float(parts[2]) if len(parts) >= 3 else None
            points.append(
                TrackPoint(
                    sequence_index=len(points),
                    recorded_at=when,
                    longitude=float(parts[0]),
                    latitude=float(parts[1]),
                    altitude_m=altitude_m,
                )
            )
    return points


def extract_polygons(placemark: Element) -> list[Polygon]:
    polygons: list[Polygon] = []
    for poly in findall(placemark, ".//kml:Polygon"):
        outer_el = find(poly, "kml:outerBoundaryIs/kml:LinearRing/kml:coordinates")
        coords = text_of(outer_el)
        if not coords:
            continue
        points = parse_coordinates(coords)
        if len(points) >= 3:
            polygons.append(Polygon(points))
    return polygons


def parse_kml_timestamp(value: str) -> datetime | None:
    try:
        normalized = value.replace("Z", "+00:00")
        dt = datetime.fromisoformat(normalized)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt
    except ValueError:
        return None


def extract_extended_data(placemark: Element) -> dict[str, str]:
    """<ExtendedData><Data name="X"><value>Y</value></Data></ExtendedData>,
    plus the simpler untyped <Data name="X">Y</Data> some exporters use.
    """
    data: dict[str, str] = {}
    for data_el in findall(placemark, ".//kml:ExtendedData/kml:Data"):
        name = data_el.get("name")
        if not name:
            continue
        value = text_of(find(data_el, "kml:value"))
        if value is None:
            value = text_of(data_el)
        if value is not None:
            data[name] = value
    return data


def to_multilinestring(lines: list[LineString]) -> MultiLineString | None:
    if not lines:
        return None
    return MultiLineString(lines) if len(lines) > 1 else MultiLineString([lines[0]])


def to_multipolygon(polygons: list[Polygon]) -> MultiPolygon | None:
    if not polygons:
        return None
    return MultiPolygon(polygons)
