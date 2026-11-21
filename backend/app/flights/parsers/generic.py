"""Shared standard-KML parsing logic, configured per manufacturer adapter.
Both DJI and XAG exports are standard OGC KML/KMZ (FLIGHT_DATA_SPEC.md §2) that
differ only in ExtendedData field naming and self-identification strings, so
the actual extraction logic lives here once; adapters just supply the
manufacturer-specific configuration (FLIGHT_DATA_SPEC.md §16).
"""

import dataclasses
from datetime import datetime

from app.flights.parsers.base import ExtractedValue, FlightParser, ParsedFlightData, ParserError
from app.flights.parsers.kml_common import (
    KML_NS,
    ensure_kml_namespace,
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


def _format_number(value: float) -> str:
    """Canonical string for a converted number: no float noise, no
    scientific notation (38441 mL -> "38.441", not "38.44100000000001")."""
    return f"{round(value, 6):.6f}".rstrip("0").rstrip(".")


# 1 mL/m² = 10 L/ha (1 mL = 0.001 L, 1 ha = 10 000 m²). Explicit and tested
# (FLIGHT_DATA_SPEC.md §9).
_ML_PER_M2_TO_L_PER_HA = 10.0
_MS_PER_SECOND = 1000.0
_ML_PER_LITRE = 1000.0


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

    # --- keys whose source unit differs from the canonical one, converted
    # explicitly here and recorded in provenance (ExtractedValue docstring) ---
    volume_ml_keys: tuple[str, ...] = ()
    duration_ms_keys: tuple[str, ...] = ()
    duration_s_keys: tuple[str, ...] = ()
    dosage_ml_per_m2_keys: tuple[str, ...] = ()
    # A start time the source states as a local wall-clock time without a
    # time zone. Never stored as started_at (that would invent a zone); kept
    # in task_metadata with a warning instead.
    local_start_keys: tuple[str, ...] = ()

    # Sets of ExtendedData field names that together identify this source
    # even when the file never names the manufacturer. Real DJI Agras exports
    # contain no "DJI" text at all (docs/research/dji-agras-bronformaten.md
    # §2.2), so keyword detection alone rejects them.
    detect_field_signatures: tuple[frozenset[str], ...] = ()

    def detect(self, filename: str, content: bytes) -> bool:
        lowered = filename.lower()
        if any(keyword in lowered for keyword in self.detect_keywords):
            return True
        try:
            root = ensure_kml_namespace(safe_parse_kml(content))
        except ParserError:
            return False
        data_names = {
            el.get("name") for el in root.iter(f"{{{KML_NS}}}Data") if el.get("name")
        }
        if any(signature <= data_names for signature in self.detect_field_signatures):
            return True
        haystack = " ".join(el.text or "" for el in root.iter() if el.text).lower()
        return any(keyword in haystack for keyword in self.detect_keywords)

    def _extract_converted(
        self,
        extended: dict[str, str],
        keys: tuple[str, ...],
        *,
        field_name: str,
        source_unit: str,
        canonical_unit: str,
        factor: float,
        extracted_values: list[ExtractedValue],
        warnings: list[str],
    ) -> float | None:
        """Read a numeric field stated in `source_unit`, convert it to
        `canonical_unit` by multiplying with `factor`, and record both values
        in provenance. None (never 0) when absent or unparseable."""
        found = _first_present(extended, keys)
        if found is None:
            return None
        key, raw = found
        try:
            value = parse_numeric_with_optional_unit(raw) * factor
        except ValueError:
            warnings.append(f"unparseable_{field_name}:{key}")
            return None
        extracted_values.append(
            ExtractedValue(
                field_name=field_name,
                source_field=key,
                source_value=raw,
                source_unit=source_unit,
                normalized_value=_format_number(value),
                normalized_unit=canonical_unit,
            )
        )
        return value

    def parse(self, content: bytes, filename: str | None = None) -> ParsedFlightData:
        root = ensure_kml_namespace(safe_parse_kml(content))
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

        application_volume_liters = self._extract_converted(
            extended,
            self.volume_ml_keys,
            field_name="application_volume_liters",
            source_unit="mL",
            canonical_unit="L",
            factor=1 / _ML_PER_LITRE,
            extracted_values=extracted_values,
            warnings=warnings,
        )
        application_dosage_value = self._extract_converted(
            extended,
            self.dosage_ml_per_m2_keys,
            field_name="application_dosage_value",
            source_unit="mL/m2",
            canonical_unit="L/ha",
            factor=_ML_PER_M2_TO_L_PER_HA,
            extracted_values=extracted_values,
            warnings=warnings,
        )
        application_dosage_unit = "L/ha" if application_dosage_value is not None else None

        duration_seconds = self._extract_converted(
            extended,
            self.duration_ms_keys,
            field_name="duration_seconds",
            source_unit="ms",
            canonical_unit="s",
            factor=1 / _MS_PER_SECOND,
            extracted_values=extracted_values,
            warnings=warnings,
        )
        if duration_seconds is None:
            duration_seconds = self._extract_converted(
                extended,
                self.duration_s_keys,
                field_name="duration_seconds",
                source_unit="s",
                canonical_unit="s",
                factor=1.0,
                extracted_values=extracted_values,
                warnings=warnings,
            )

        task_metadata: dict = {}
        if found := _first_present(extended, self.local_start_keys):
            key, raw = found
            try:
                local = datetime.fromisoformat(raw.strip())
            except ValueError:
                warnings.append(f"unparseable_local_start:{key}")
            else:
                if local.tzinfo is None:
                    task_metadata["reported_local_start"] = local.isoformat()
                    task_metadata["reported_local_start_source_field"] = key
                    warnings.append("start_time_without_timezone")
                elif started_at is None:
                    # A zone-aware start the source states directly: usable
                    # as-is when there is no track to take one from.
                    started_at = local
                    extracted_values.append(
                        ExtractedValue(field_name="started_at", source_field=key, source_value=raw)
                    )
                    if "timestamps_missing" in warnings:
                        warnings.remove("timestamps_missing")

        application_volume_liters_from_l = None
        if application_volume_liters is None and (found := _first_present(extended, self.volume_keys)):
            key, value = found
            try:
                application_volume_liters_from_l = parse_numeric_with_optional_unit(value)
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
        if application_volume_liters is None:
            application_volume_liters = application_volume_liters_from_l

        # FLIGHT_DATA_SPEC.md §14 "application data unavailable": only when the
        # source carries no application data at all. A missing product name
        # alone (volume/dose present) is its own, narrower warning.
        if application_product is None:
            if application_volume_liters is None and application_dosage_value is None:
                warnings.append("application_data_unavailable")
            else:
                warnings.append("application_product_unavailable")

        task_name = text_of(find(document, "kml:name"))
        if task_name:
            task_metadata["document_name"] = task_name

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
            duration_seconds=duration_seconds,
            task_type=task_name,
            task_metadata=task_metadata,
            application_product=application_product,
            application_dosage_value=application_dosage_value,
            application_dosage_unit=application_dosage_unit,
            application_volume_liters=application_volume_liters,
            swath_width_m=swath_width_m,
            source_specific_data={self.manufacturer_name.lower(): extended} if extended else {},
            extracted_values=extracted_values,
            warnings=warnings,
        )
