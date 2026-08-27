from xml.etree.ElementTree import fromstring

from app.flights.parsers.kml_common import GX_NS, KML_NS, extract_track_points

_NSMAP = f'xmlns="{KML_NS}" xmlns:gx="{GX_NS}"'


def _placemark(track_body: str) -> object:
    return fromstring(f"""<Placemark {_NSMAP}><gx:Track>{track_body}</gx:Track></Placemark>""")


def test_extract_track_points_pairs_when_and_coord_in_order() -> None:
    placemark = _placemark(
        "<when>2026-06-01T08:00:00Z</when><gx:coord>5.12 52.09 30</gx:coord>"
        "<when>2026-06-01T08:00:10Z</when><gx:coord>5.13 52.10 35</gx:coord>"
    )
    points = extract_track_points(placemark)

    assert len(points) == 2
    assert points[0].sequence_index == 0
    assert points[0].longitude == 5.12
    assert points[0].latitude == 52.09
    assert points[0].altitude_m == 30.0
    assert points[1].sequence_index == 1
    assert points[1].recorded_at > points[0].recorded_at


def test_extract_track_points_handles_missing_altitude() -> None:
    # gx:coord is "lon lat" with no third (altitude) component.
    placemark = _placemark("<when>2026-06-01T08:00:00Z</when><gx:coord>5.12 52.09</gx:coord>")
    points = extract_track_points(placemark)

    assert len(points) == 1
    assert points[0].altitude_m is None


def test_extract_track_points_truncates_on_count_mismatch() -> None:
    # Three <when> but only two <gx:coord> - malformed, must not crash or
    # guess a pairing; truncates to the shorter list.
    placemark = _placemark(
        "<when>2026-06-01T08:00:00Z</when>"
        "<when>2026-06-01T08:00:10Z</when>"
        "<when>2026-06-01T08:00:20Z</when>"
        "<gx:coord>5.12 52.09 30</gx:coord>"
        "<gx:coord>5.13 52.10 35</gx:coord>"
    )
    points = extract_track_points(placemark)
    assert len(points) == 2


def test_extract_track_points_empty_without_a_track() -> None:
    placemark = fromstring(f'<Placemark {_NSMAP}><name>no track here</name></Placemark>')
    assert extract_track_points(placemark) == []
