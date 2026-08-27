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
