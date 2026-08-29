import io
import zipfile

import pytest

from app.flights.ingestion.models import SourceFormat
from app.flights.parsers.base import ParserError
from app.flights.parsers.registry import is_xlsx, parse_enrichment_source, parse_flight_source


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


def test_is_xlsx_routes_by_extension_not_zip_magic(dji_sample_xlsx_bytes: bytes) -> None:
    # XLSX and KMZ share ZIP magic bytes - routing must be by extension.
    assert is_xlsx("report.xlsx", dji_sample_xlsx_bytes) is True
    assert is_xlsx("mission.kmz", dji_sample_xlsx_bytes) is False


def test_parse_enrichment_source_identifies_dji_xlsx(dji_sample_xlsx_bytes: bytes) -> None:
    source_format, parsed = parse_enrichment_source("agms_flight_record.xlsx", dji_sample_xlsx_bytes)
    assert source_format == SourceFormat.DJI_XLSX
    assert parsed.manufacturer == "DJI"
    assert len(parsed.rows) == 5
