"""DJI KML/KMZ adapter (FLIGHT_DATA_SPEC.md §2). DJI Agras exports are standard
OGC KML/KMZ with vendor fields in ExtendedData; extraction logic is shared via
GenericKmlFlightParser, configured here with DJI-specific field-name candidates
(FLIGHT_DATA_SPEC.md §16). Key candidates are best-effort - unrecognized field
names are preserved verbatim in source_specific_data rather than dropped.

Version 2 adds the field names of real Agras Management Platform (AGMS)
exports, verified against the AcreConnect demo set
(docs/research/dji-agras-bronformaten.md §2.2, §5a): the KML has no
namespace and never names DJI, its ExtendedData keys use spaces
("Flight Controller ID", "Pilot Name", "Spray amount"), and the flight's
date and time live only in the file name.
"""

import re
from datetime import datetime

from app.flights.ingestion.models import SourceFormat
from app.flights.parsers.base import ParsedFlightData
from app.flights.parsers.generic import GenericKmlFlightParser

# "<Aircraft Name>_<YYYYMMDDhhmmss>_R<record id>.kml" - the AGMS export name.
# DJI puts the flight date in the file name only (research doc §2.1).
_AGMS_FILENAME = re.compile(r"_(?P<stamp>\d{14})_(?P<record>R\d+)\.km[lz]$", re.IGNORECASE)


class DJIParser(GenericKmlFlightParser):
    source_format = SourceFormat.DJI_KML
    parser_version = "2"
    manufacturer_name = "DJI"
    detect_keywords = ("dji", "agras")
    # Real AGMS exports never say "DJI"; these field names together identify
    # one (research doc §2.2).
    detect_field_signatures = (frozenset({"Flight Controller ID", "Spray amount"}),)

    # "Aircraft Name" is deliberately NOT a model or serial candidate: it is
    # the operator's nickname for the aircraft (research doc §4.2) - kept
    # verbatim in source_specific_data. "Flight Controller ID" is the flight
    # controller's hardware serial, stable per aircraft.
    aircraft_model_keys = ("DroneModel", "AircraftModel", "Model", "droneModel")
    aircraft_serial_keys = ("Flight Controller ID", "DroneSN", "AircraftSN", "SerialNumber")
    swath_width_keys = (
        "SprayWidth", "Width", "Route Spacing", "RouteSpacing", "Route_Spacing", "SpreadWidth",
    )
    product_keys = ("Product", "Chemical", "SprayMaterial")
    volume_keys = ("SprayVolume", "Volume", "TotalVolume")
    # AGMS "Spray amount" is millilitres [afgeleid]: 34 000-39 000 per 7-8
    # minute flight = one 40 L tank; as litres it would be 38 000 L per flight
    # (research doc §5a).
    volume_ml_keys = ("Spray amount",)
    # AGMS "Flight Time" is milliseconds: 461 899 = 7.7 min, consistent with
    # the 11-14 minute spacing between consecutive file-name timestamps.
    duration_ms_keys = ("Flight Time",)
    pilot_name_keys = (
        "Pilot Name", "Pilot_Name", "PilotName", "Pliot_Name", "PliotName", "FlyerName",
    )
    # "Task Area" is deliberately not mapped: its unit follows the account's
    # locale (acres in the US demo set, research doc §5a), so it is kept
    # verbatim in source_specific_data rather than converted on a guess.

    def parse(self, content: bytes, filename: str | None = None) -> ParsedFlightData:
        parsed = super().parse(content, filename)
        match = _AGMS_FILENAME.search(filename or "")
        if match is None:
            return parsed
        try:
            stamp = datetime.strptime(match.group("stamp"), "%Y%m%d%H%M%S")
        except ValueError:
            parsed.warnings.append("unparseable_filename_timestamp")
            return parsed
        # The time zone of this timestamp is not established (research doc
        # §5a: the demo set fits UTC+8, DJI's server time, better than local
        # time - unverified). It is recorded, not turned into started_at.
        parsed.task_metadata["filename_timestamp"] = stamp.isoformat()
        parsed.task_metadata["filename_timestamp_timezone"] = "unverified"
        parsed.task_metadata["record_id"] = match.group("record")
        parsed.warnings.append("start_time_from_filename_timezone_unverified")
        return parsed
