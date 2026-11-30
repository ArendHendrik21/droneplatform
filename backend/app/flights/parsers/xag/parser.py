"""XAG KML/KMZ adapter (FLIGHT_DATA_SPEC.md §2). Same standard-KML shape as
DJI, different ExtendedData field-name conventions (FLIGHT_DATA_SPEC.md §16).

Version 2 adds the field names of a real XAG export (verified against the
demo file in the operator's "T50 data" folder; research notes in
docs/research/dji-agras-bronformaten.md §5b): lower-case keys with spaces
and units in brackets, e.g. "work duration" = "9912.64(s)".
"""

from app.flights.ingestion.models import SourceFormat
from app.flights.parsers.generic import GenericKmlFlightParser


class XAGParser(GenericKmlFlightParser):
    source_format = SourceFormat.XAG_KML
    parser_version = "2"
    manufacturer_name = "XAG"
    detect_keywords = ("xag", "xaircraft")
    detect_field_signatures = (frozenset({"serial number", "work area", "total dosage"}),)

    # "aircraft name" is a nickname/registration (e.g. "N628RZ-1"), not a
    # model - kept in source_specific_data only.
    aircraft_model_keys = ("Model", "DeviceModel", "MachineType")
    aircraft_serial_keys = ("serial number", "SN", "DeviceSN", "MachineSN")
    swath_width_keys = ("spray width", "SprayWidth", "Width", "OperationWidth")
    product_keys = ("Product", "Material", "SprayMaterial")
    volume_keys = ("Volume", "SprayVolume", "TotalVolume")
    volume_ml_keys = ("total dosage",)
    dosage_ml_per_m2_keys = ("dosage",)
    duration_s_keys = ("work duration",)
    # "work time" is a local wall-clock start ("2025-09-02 15:10:56") with no
    # zone: recorded in task_metadata, never as started_at.
    local_start_keys = ("work time",)
    # "user name" is a masked phone number, not a person's name - not mapped
    # to pilot_name. No XAG pilot-name field has been seen in a real file.
    pilot_name_keys = ("PilotName", "Pilot_Name", "OperatorName")
