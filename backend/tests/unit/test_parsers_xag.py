from app.flights.parsers.xag.parser import XAGParser


def test_xag_detect_by_filename() -> None:
    parser = XAGParser()
    assert parser.detect("XAG_P100_field7.kml", b"") is True


def test_xag_detect_by_content(xag_sample_kml_bytes: bytes) -> None:
    parser = XAGParser()
    assert parser.detect("mission.kml", xag_sample_kml_bytes) is True


def test_xag_parse_extracts_route_and_boundary(xag_sample_kml_bytes: bytes) -> None:
    parser = XAGParser()
    result = parser.parse(xag_sample_kml_bytes)

    assert result.route_geometry is not None
    assert result.field_boundary_geometry is not None
    assert result.aircraft_manufacturer == "XAG"
    assert result.aircraft_model == "XAG P100"
    assert result.aircraft_identifier == "XAG-9988776655"
    assert result.swath_width_m == 7.0
    assert result.application_product == "Fungicide ABC"
    assert result.application_volume_liters == 85.0


def test_xag_parse_has_no_track_points(xag_sample_kml_bytes: bytes) -> None:
    # The XAG fixture has only a plain, untimed <LineString> - no gx:Track -
    # so there is no verified per-point observation to preserve.
    parser = XAGParser()
    result = parser.parse(xag_sample_kml_bytes)
    assert result.track_points == []


def test_xag_parse_missing_timestamps_is_warned(xag_sample_kml_bytes: bytes) -> None:
    parser = XAGParser()
    result = parser.parse(xag_sample_kml_bytes)

    assert result.started_at is None
    assert result.ended_at is None
    assert "timestamps_missing" in result.warnings


def test_xag_and_dji_use_distinct_source_specific_namespaces(xag_sample_kml_bytes: bytes) -> None:
    parser = XAGParser()
    result = parser.parse(xag_sample_kml_bytes)
    assert "xag" in result.source_specific_data
    assert "dji" not in result.source_specific_data
