import io
import zipfile

import pytest

from app.flights.ingestion.models import SourceFormat
from app.flights.parsers.base import ParserError
from app.flights.parsers.registry import parse_flight_source


def test_parse_flight_source_identifies_dji_kml(dji_sample_kml_bytes: bytes) -> None:
    source_format, parsed = parse_flight_source("mission.kml", dji_sample_kml_bytes)
    assert source_format == SourceFormat.DJI_KML
    assert parsed.aircraft_manufacturer == "DJI"


def test_parse_flight_source_identifies_xag_kml(xag_sample_kml_bytes: bytes) -> None:
    source_format, parsed = parse_flight_source("mission.kml", xag_sample_kml_bytes)
    assert source_format == SourceFormat.XAG_KML
    assert parsed.aircraft_manufacturer == "XAG"


def test_parse_flight_source_identifies_dji_kmz(dji_sample_kml_bytes: bytes) -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("doc.kml", dji_sample_kml_bytes)

    source_format, parsed = parse_flight_source("mission.kmz", buf.getvalue())
    assert source_format == SourceFormat.DJI_KMZ
    assert parsed.route_geometry is not None


def test_parse_flight_source_raises_for_unrecognized_manufacturer() -> None:
    generic_kml = b"""<?xml version="1.0"?>
    <kml xmlns="http://www.opengis.net/kml/2.2">
      <Document><name>Generic export with no vendor markers</name></Document>
    </kml>"""
    with pytest.raises(ParserError, match="Could not identify"):
        parse_flight_source("mission.kml", generic_kml)
