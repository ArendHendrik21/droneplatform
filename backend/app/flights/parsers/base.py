"""Parser architecture (FLIGHT_DATA_SPEC.md §5). Every manufacturer adapter
implements this interface; the normalization layer only ever depends on
ParsedFlightData, never on a specific vendor's XML shape.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime

from shapely.geometry.base import BaseGeometry

from app.flights.ingestion.models import SourceFormat


class ParserError(Exception):
    """Raised when a source file cannot be parsed at all (malformed, unsupported
    structure). Distinct from a warning, which allows parsing to continue with
    partial data (FLIGHT_DATA_SPEC.md §14).
    """


@dataclass(frozen=True, slots=True)
class TrackPoint:
    """One verified as-flown observation from a gx:Track: a real position and
    recorded timestamp, with altitude when the source provided it. Never
    built from a plain, untimed <LineString> - only a gx:Track pairs a
    position with a genuine per-point timestamp (FLIGHT_DATA_SPEC.md §7, §11).
    """

    sequence_index: int
    recorded_at: datetime
    longitude: float
    latitude: float
    altitude_m: float | None = None


@dataclass(frozen=True, slots=True)
class ExtractedValue:
    """One raw value pulled from the source, carrying enough to build a
    provenance record later (FLIGHT_DATA_SPEC.md §15). Parsers never convert
    units themselves beyond what's needed to populate this - normalization owns
    canonical-unit conversion.
    """

    field_name: str
    source_field: str
    source_value: str
    source_unit: str | None = None


@dataclass(slots=True)
class ParsedFlightData:
    """Output of a parser's parse() step - source-shaped, not yet normalized
    into canonical units. One instance per source file.
    """

    source_format: SourceFormat
    parser_version: str

    aircraft_manufacturer: str | None = None
    aircraft_model: str | None = None
    aircraft_identifier: str | None = None
    # Source-reported pilot/operator name, distinct from any internal
    # application user (ADR 0002 decision 5). Best-effort from KML
    # ExtendedData where a manufacturer exposes it - unverified against real
    # DJI/XAG files today, so this stays None unless a candidate key is
    # actually present (ARCHITECTURE.md §2.4), exactly like every other
    # ExtendedData-derived field.
    pilot_name: str | None = None

    started_at: datetime | None = None
    ended_at: datetime | None = None

    route_geometry: BaseGeometry | None = None
    field_boundary_geometry: BaseGeometry | None = None
    track_points: list[TrackPoint] = field(default_factory=list)

    task_type: str | None = None
    task_metadata: dict = field(default_factory=dict)

    application_product: str | None = None
    application_dosage_value: float | None = None
    application_dosage_unit: str | None = None
    application_volume_liters: float | None = None
    swath_width_m: float | None = None  # needed for coverage; never guessed if absent

    source_specific_data: dict = field(default_factory=dict)
    extracted_values: list[ExtractedValue] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


class FlightParser(ABC):
    source_format: SourceFormat
    parser_version: str

    @abstractmethod
    def detect(self, filename: str, content: bytes) -> bool:
        """Best-effort format sniff, used to route a file to this parser."""

    @abstractmethod
    def parse(self, content: bytes) -> ParsedFlightData:
        """Parse raw file bytes (already-extracted KML, not a KMZ zip) into
        ParsedFlightData. Raises ParserError on unrecoverable malformed input.
        """


@dataclass(frozen=True, slots=True)
class EnrichmentRow:
    """One row of a multi-flight enrichment report (e.g. one Excel row).
    Unlike ParsedFlightData, a single enrichment file yields many of these -
    each is matched against an existing Flight independently
    (docs/adr/0002-multi-source-flight-and-xlsx-enrichment.md).
    """

    row_index: int
    started_at: datetime | None
    ended_at: datetime | None
    duration_seconds: float | None
    task_type: str | None
    pilot_name: str | None
    aircraft_nickname: str | None
    battery_serial_number: str | None
    raw_row_data: dict[str, str]
    warnings: list[str] = field(default_factory=list)


@dataclass(slots=True)
class ParsedEnrichmentData:
    """Output of an EnrichmentFileParser's parse_enrichment() step."""

    source_format: SourceFormat
    parser_version: str
    manufacturer: str
    rows: list[EnrichmentRow] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


class EnrichmentFileParser(ABC):
    """Interface for a source that enriches existing Flights rather than
    defining a new one (FLIGHT_DATA_SPEC.md is extended for this in ADR 0002).
    Structurally distinct from FlightParser because one file produces many
    row-level records, not one flight.
    """

    source_format: SourceFormat
    parser_version: str

    @abstractmethod
    def detect(self, filename: str, content: bytes) -> bool:
        """Best-effort format sniff, used to route a file to this parser."""

    @abstractmethod
    def parse_enrichment(self, content: bytes) -> ParsedEnrichmentData:
        """Parse raw file bytes into ParsedEnrichmentData. Raises ParserError
        on unrecoverable malformed input or a missing required structure
        (e.g. no 'flight record' sheet).
        """
