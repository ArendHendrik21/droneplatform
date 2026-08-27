from app.flights.parsers.dji.parser import DJIParser


def test_dji_detect_by_filename() -> None:
    parser = DJIParser()
    assert parser.detect("DJI_Agras_Mission_001.kml", b"") is True


def test_dji_detect_by_content(dji_sample_kml_bytes: bytes) -> None:
    parser = DJIParser()
    assert parser.detect("mission.kml", dji_sample_kml_bytes) is True


def test_dji_parse_extracts_route_and_boundary(dji_sample_kml_bytes: bytes) -> None:
    parser = DJIParser()
    result = parser.parse(dji_sample_kml_bytes)

    assert result.route_geometry is not None
    assert result.field_boundary_geometry is not None
    # Planned-route LineString (6 pts) + gx:Track (4 pts) = 2 line segments.
    assert result.route_geometry.geom_type == "MultiLineString"
    assert len(result.route_geometry.geoms) == 2


def test_dji_parse_extracts_aircraft_and_application_fields(dji_sample_kml_bytes: bytes) -> None:
    parser = DJIParser()
    result = parser.parse(dji_sample_kml_bytes)

    assert result.aircraft_manufacturer == "DJI"
    assert result.aircraft_model == "DJI Agras T40"
    assert result.aircraft_identifier == "1AB2C3D4E5F6"
    assert result.swath_width_m == 6.5
    assert result.application_product == "Herbicide XYZ"
    assert result.application_volume_liters == 120.5
    assert result.source_specific_data == {
        "dji": {
            "DroneModel": "DJI Agras T40",
            "DroneSN": "1AB2C3D4E5F6",
            "SprayWidth": "6.5",
            "Product": "Herbicide XYZ",
            "SprayVolume": "120.5",
        }
    }


def test_dji_parse_extracts_track_points_with_altitude(dji_sample_kml_bytes: bytes) -> None:
    # The DJI fixture's gx:Track has 4 points, each with a real altitude -
    # this must not be silently dropped (see the flight-data-model review).
    parser = DJIParser()
    result = parser.parse(dji_sample_kml_bytes)

    assert len(result.track_points) == 4
    assert [p.sequence_index for p in result.track_points] == [0, 1, 2, 3]
    assert all(p.altitude_m == 30.0 for p in result.track_points)
    assert result.track_points[0].longitude == 5.1205
    assert result.track_points[0].latitude == 52.0905
    assert result.track_points[-1].recorded_at > result.track_points[0].recorded_at


def test_dji_parse_extracts_timestamps(dji_sample_kml_bytes: bytes) -> None:
    parser = DJIParser()
    result = parser.parse(dji_sample_kml_bytes)

    assert result.started_at is not None
    assert result.ended_at is not None
    assert result.started_at < result.ended_at
    assert "timestamps_missing" not in result.warnings


def test_dji_parse_records_extracted_value_provenance_sources(dji_sample_kml_bytes: bytes) -> None:
    parser = DJIParser()
    result = parser.parse(dji_sample_kml_bytes)

    fields = {v.field_name: v for v in result.extracted_values}
    assert fields["aircraft_model"].source_field == "DroneModel"
    assert fields["aircraft_model"].source_value == "DJI Agras T40"
    assert fields["swath_width_m"].source_unit == "m"


def test_dji_parse_missing_data_is_warned_not_invented() -> None:
    minimal_kml = b"""<?xml version="1.0"?>
    <kml xmlns="http://www.opengis.net/kml/2.2">
      <Document><name>DJI Empty Mission</name>
        <Placemark><name>no geometry</name></Placemark>
      </Document>
    </kml>"""
    parser = DJIParser()
    result = parser.parse(minimal_kml)

    assert result.route_geometry is None
    assert result.field_boundary_geometry is None
    assert result.swath_width_m is None
    assert result.application_product is None
    assert "route_missing" in result.warnings
    assert "field_boundary_missing" in result.warnings
    assert "application_data_unavailable" in result.warnings
