// Maps the exact warning codes this platform actually produces (see
// backend/app/flights/parsers/generic.py, backend/app/geospatial/coverage.py,
// backend/app/flights/normalization/service.py) to customer-readable text.
// An unrecognized code falls back to itself rather than inventing an
// explanation - that would misrepresent a warning this UI hasn't verified.
const KNOWN_WARNING_PREFIXES: [string, string][] = [
  ["route_missing", "No flight route/track was found in the uploaded file."],
  ["field_boundary_missing", "No field boundary was found in the uploaded file."],
  [
    "timestamps_missing",
    "The uploaded file did not include flight timestamps, so the exact start and end time are unavailable.",
  ],
  [
    "start_time_from_filename_timezone_unverified",
    "The flight time comes from the file name only; its time zone is not confirmed, so it is not used as the start time.",
  ],
  [
    "start_time_without_timezone",
    "The file states a local start time without a time zone, so it is not used as the start time.",
  ],
  [
    "application_product_unavailable",
    "The uploaded file did not name the product applied; volume or dose is available.",
  ],
  [
    "application_data_unavailable",
    "The uploaded file did not include product/application information.",
  ],
  [
    "unparseable_swath_width",
    "The spray/spread width in the uploaded file could not be read as a number.",
  ],
  ["unparseable_volume", "The application volume in the uploaded file could not be read as a number."],
  [
    "unparseable_application_volume_liters",
    "The application volume in the uploaded file could not be read as a number.",
  ],
  ["unparseable_application_dosage_value", "The dose in the uploaded file could not be read as a number."],
  ["unparseable_duration_seconds", "The flight duration in the uploaded file could not be read as a number."],
  ["unparseable_local_start", "The start time in the uploaded file could not be read."],
  ["unparseable_filename_timestamp", "The flight time in the file name could not be read."],
  [
    "duration_unavailable",
    "Flight duration could not be calculated because a start or end time is missing.",
  ],
  [
    "coverage_percentage_unavailable",
    "Coverage percentage could not be calculated because the field area is unknown.",
  ],
  [
    "coverage_unavailable: no route or field boundary geometry",
    "Coverage could not be calculated: no route or field boundary was found.",
  ],
  ["field_area_unavailable", "Field area could not be calculated because no field boundary was found."],
  ["coverage_unavailable: no route geometry", "Coverage could not be calculated: no flight route was found."],
  [
    "coverage_unavailable: application/swath width",
    "Coverage could not be calculated because the spray/spread width is not present in the uploaded file.",
  ],
];

export function describeQualityWarning(code: string): string {
  const match = KNOWN_WARNING_PREFIXES.find(([prefix]) => code.startsWith(prefix));
  return match ? match[1] : code;
}
