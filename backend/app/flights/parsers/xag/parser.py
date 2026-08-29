"""XAG KML/KMZ adapter (FLIGHT_DATA_SPEC.md §2). Same standard-KML shape as
DJI, different ExtendedData field-name conventions (FLIGHT_DATA_SPEC.md §16).
"""

from app.flights.ingestion.models import SourceFormat
from app.flights.parsers.generic import GenericKmlFlightParser


class XAGParser(GenericKmlFlightParser):
    source_format = SourceFormat.XAG_KML
    parser_version = "1"
    manufacturer_name = "XAG"
    detect_keywords = ("xag", "xaircraft")

    aircraft_model_keys = ("Model", "DeviceModel", "MachineType")
    aircraft_serial_keys = ("SN", "DeviceSN", "MachineSN")
    swath_width_keys = ("SprayWidth", "Width", "OperationWidth")
    product_keys = ("Product", "Material", "SprayMaterial")
    volume_keys = ("Volume", "SprayVolume", "TotalVolume")
    # No XAG pilot-name field is documented or fixture-backed anywhere in the
    # research; these are speculative-but-harmless tolerant candidates in the
    # same spirit as the other key lists here, never assumed present.
    pilot_name_keys = ("PilotName", "Pilot_Name", "OperatorName")
