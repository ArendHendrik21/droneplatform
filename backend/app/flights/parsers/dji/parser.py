"""DJI KML/KMZ adapter (FLIGHT_DATA_SPEC.md §2). DJI Agras exports are standard
OGC KML/KMZ with vendor fields in ExtendedData; extraction logic is shared via
GenericKmlFlightParser, configured here with DJI-specific field-name candidates
(FLIGHT_DATA_SPEC.md §16). Key candidates are best-effort - unrecognized field
names are preserved verbatim in source_specific_data rather than dropped.
"""

from app.flights.ingestion.models import SourceFormat
from app.flights.parsers.generic import GenericKmlFlightParser


class DJIParser(GenericKmlFlightParser):
    source_format = SourceFormat.DJI_KML
    parser_version = "1"
    manufacturer_name = "DJI"
    detect_keywords = ("dji", "agras")

    aircraft_model_keys = ("DroneModel", "AircraftModel", "Model", "droneModel")
    aircraft_serial_keys = ("DroneSN", "AircraftSN", "SerialNumber")
    swath_width_keys = ("SprayWidth", "Width", "RouteSpacing", "SpreadWidth")
    product_keys = ("Product", "Chemical", "SprayMaterial")
    volume_keys = ("SprayVolume", "Volume", "TotalVolume")
