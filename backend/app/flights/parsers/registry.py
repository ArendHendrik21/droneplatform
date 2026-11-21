"""Source detection + parser dispatch (FLIGHT_DATA_SPEC.md §5; ARCHITECTURE.md §9).
Adding a manufacturer means adding one parser instance here - the ingestion
pipeline and normalization layer are untouched (FLIGHT_DATA_SPEC.md §21).
"""

from app.flights.ingestion.models import SourceFormat
from app.flights.parsers.base import (
    EnrichmentFileParser,
    FlightParser,
    ParsedEnrichmentData,
    ParsedFlightData,
    ParserError,
)
from app.flights.parsers.dji.excel_parser import DJIExcelParser
from app.flights.parsers.dji.parser import DJIParser
from app.flights.parsers.security import safe_extract_kml_from_kmz
from app.flights.parsers.xag.parser import XAGParser

_PARSERS: list[FlightParser] = [DJIParser(), XAGParser()]
_ENRICHMENT_PARSERS: list[EnrichmentFileParser] = [DJIExcelParser()]

_KMZ_VARIANT = {
    SourceFormat.DJI_KML: SourceFormat.DJI_KMZ,
    SourceFormat.XAG_KML: SourceFormat.XAG_KMZ,
}

_KMZ_MAGIC = (b"PK\x03\x04", b"PK\x05\x06")


def is_xlsx(filename: str, content: bytes) -> bool:
    """XLSX and KMZ are both ZIP containers and share the same magic bytes -
    routing is by extension, since content alone cannot distinguish them
    (ADR 0002 decision 4)."""
    return filename.lower().endswith(".xlsx")


def is_kmz(filename: str, content: bytes) -> bool:
    if filename.lower().endswith(".kmz"):
        return True
    return content[:4] in _KMZ_MAGIC


def extract_kml_bytes(filename: str, content: bytes) -> bytes:
    return safe_extract_kml_from_kmz(content) if is_kmz(filename, content) else content


def identify_parser(filename: str, kml_content: bytes) -> FlightParser:
    for parser in _PARSERS:
        if parser.detect(filename, kml_content):
            return parser
    raise ParserError("Could not identify a supported drone source format (DJI/XAG) for this file")


def identify_enrichment_parser(filename: str, content: bytes) -> EnrichmentFileParser:
    for parser in _ENRICHMENT_PARSERS:
        if parser.detect(filename, content):
            return parser
    raise ParserError("Could not identify a supported enrichment source format (DJI Excel) for this file")


def parse_enrichment_source(
    filename: str, raw_content: bytes
) -> tuple[SourceFormat, ParsedEnrichmentData]:
    """Full detect -> parse pipeline for one uploaded enrichment file (ADR 0002)."""
    parser = identify_enrichment_parser(filename, raw_content)
    parsed = parser.parse_enrichment(raw_content)
    return parsed.source_format, parsed


def parse_flight_source(filename: str, raw_content: bytes) -> tuple[SourceFormat, ParsedFlightData]:
    """Full detect -> (KMZ-extract) -> parse pipeline for one uploaded file.
    Returns the resolved SourceFormat (including the KMZ vs KML variant) and
    the parsed data.
    """
    kmz = is_kmz(filename, raw_content)
    kml_bytes = extract_kml_bytes(filename, raw_content)
    parser = identify_parser(filename, kml_bytes)
    parsed = parser.parse(kml_bytes, filename=filename)

    resolved_format = parsed.source_format
    if kmz:
        resolved_format = _KMZ_VARIANT.get(parsed.source_format, parsed.source_format)
    parsed.source_format = resolved_format

    return resolved_format, parsed
