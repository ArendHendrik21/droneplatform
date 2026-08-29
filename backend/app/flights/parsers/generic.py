"""Shared standard-KML parsing logic, configured per manufacturer adapter.
Both DJI and XAG exports are standard OGC KML/KMZ (FLIGHT_DATA_SPEC.md §2) that
differ only in ExtendedData field naming and self-identification strings, so
the actual extraction logic lives here once; adapters just supply the
manufacturer-specific configuration (FLIGHT_DATA_SPEC.md §16).
"""

import dataclasses

from app.flights.parsers.base import ExtractedValue, FlightParser, ParsedFlightData, ParserError
from app.flights.parsers.kml_common import (
    extract_extended_data,
    extract_linestrings,
    extract_polygons,
    extract_track_points,
    extract_track_timestamps,
    find,
    findall,
    text_of,
    to_multilinestring,
    to_multipolygon,
)
from app.flights.parsers.security import safe_parse_kml
from app.flights.parsers.text_utils import parse_numeric_with_optional_unit, sanitize_source_string


def _first_present(data: dict[str, str], keys: tuple[str, ...]) -> tuple[str, str] | None:
    for key in keys:
        if key in data and data[key]:
            return key, data[key]
    return None


class GenericKmlFlightParser(FlightParser):
    """Subclasses must set: source_format, parser_version, manufacturer_name,
    detect_keywords, and the ExtendedData key-candidate tuples below. Key
    candidates are best-effort: a field stays None (never invented) when no
    candidate key is present in the source (ARCHITECTURE.md §2.4).
    """

    manufacturer_name: str
    detect_keywords: tuple[str, ...]
    aircraft_model_keys: tuple[str, ...] = ()
    aircraft_serial_keys: tuple[str, ...] = ()
    swath_width_keys: tuple[str, ...] = ()
    product_keys: tuple[str, ...] = ()
    volume_keys: tuple[str, ...] = ()
    # Source-reported pilot name (ADR 0002 decision 5) - no candidate key here
    # is verified against a real DJI/XAG KML (see the ADR's "explicitly
    # deferred" section), so this is purely best-effort and never assumed
    # present.
    pilot_name_keys: tuple[str, ...] = ()

    def detect(self, filename: str, content: bytes) -> bool:
        lowered = filename.lower()
        if any(keyword in lowered for keyword in self.detect_keywords):
            return True
        try:
            root = safe_parse_kml(content)
        except ParserError:
            return False
        haystack = " ".join(el.text or "" for el in root.iter() if el.text).lower()
        return any(keyword in haystack for keyword in self.detect_keywords)

    def parse(self, content: bytes) -> ParsedFlightData:
        root = safe_parse_kml(content)
        found_document = find(root, "kml:Document")
        document = found_document if found_document is not None else root

        placemarks = findall(document, ".//kml:Placemark")
        if not placemarks:
            raise ParserError(f"{self.manufacturer_name} KML contains no Placemark elements")

        route_lines = []
        boundary_polygons = []
        all_timestamps = []
        all_track_points = []
        extended: dict[str, str] = {}

        for placemark in placemarks:
            route_lines.extend(extract_linestrings(placemark))
            boundary_polygons.extend(extract_polygons(placemark))
            all_timestamps.extend(extract_track_timestamps(placemark))
            all_track_points.extend(extract_track_points(placemark))
            for key, value in extract_extended_data(placemark).items():
                cleaned = sanitize_source_string(value)
                if cleaned is not None:
                    extended[key] = cleaned

        # extract_track_points numbers each placemark's points from 0 - a
        # flight's full track spans potentially multiple placemarks, so
        # sequence_index must be renumbered across the whole flight here.
        all_track_points = [
            dataclasses.replace(point, sequence_index=i) for i, point in enumerate(all_track_points)
        ]

        route_geometry = to_multilinestring(route_lines)
        field_boundary_geometry = to_multipolygon(boundary_polygons)

        extracted_values: list[ExtractedValue] = []
        warnings: list[str] = []

        if route_geometry is None:
            warnings.append("route_missing")
        if field_boundary_geometry is None:
            warnings.append("field_boundary_missing")

        started_at = min(all_timestamps) if all_timestamps else None
        ended_at = max(all_timestamps) if all_timestamps else None
        if not all_timestamps:
            warnings.append("timestamps_missing")

        aircraft_model = None
        if found := _first_present(extended, self.aircraft_model_keys):
            key, value = found
            aircraft_model = value
            extracted_values.append(
                ExtractedValue(field_name="aircraft_model", source_field=key, source_value=value)
            )

        aircraft_identifier = None
        if found := _first_present(extended, self.aircraft_serial_keys):
            key, value = found
            aircraft_identifier = value
            extracted_values.append(
                ExtractedValue(field_name="aircraft_identifier", source_field=key, source_value=value)
            )

        pilot_name = None
        if found := _first_present(extended, self.pilot_name_keys):
            key, value = found
            pilot_name = value
            extracted_values.append(
                ExtractedValue(field_name="pilot_name", source_field=key, source_value=value)
            )

        swath_width_m = None
        if found := _first_present(extended, self.swath_width_keys):
            key, value = found
            try:
                swath_width_m = parse_numeric_with_optional_unit(value)
                extracted_values.append(
                    ExtractedValue(
                        field_name="swath_width_m", source_field=key, source_value=value, source_unit="m"
                    )
                )
            except ValueError:
                warnings.append(f"unparseable_swath_width:{key}")

        application_product = None
        if found := _first_present(extended, self.product_keys):
            key, value = found
            application_product = value
            extracted_values.append(
                ExtractedValue(field_name="application_product", source_field=key, source_value=value)
            )
        else:
            warnings.append("application_data_unavailable")

        application_volume_liters = None
        if found := _first_present(extended, self.volume_keys):
            key, value = found
            try:
                application_volume_liters = parse_numeric_with_optional_unit(value)
                extracted_values.append(
                    ExtractedValue(
                        field_name="application_volume_liters",
                        source_field=key,
                        source_value=value,
                        source_unit="L",
                    )
                )
            except ValueError:
                warnings.append(f"unparseable_volume:{key}")

        task_name = text_of(find(document, "kml:name"))

        return ParsedFlightData(
            source_format=self.source_format,
            parser_version=self.parser_version,
            aircraft_manufacturer=self.manufacturer_name,
            aircraft_model=aircraft_model,
            aircraft_identifier=aircraft_identifier,
            pilot_name=pilot_name,
            started_at=started_at,
            ended_at=ended_at,
            route_geometry=route_geometry,
            field_boundary_geometry=field_boundary_geometry,
            track_points=all_track_points,
            task_type=task_name,
            task_metadata={"document_name": task_name} if task_name else {},
            application_product=application_product,
            application_volume_liters=application_volume_liters,
            swath_width_m=swath_width_m,
            source_specific_data={self.manufacturer_name.lower(): extended} if extended else {},
            extracted_values=extracted_values,
            warnings=warnings,
        )
