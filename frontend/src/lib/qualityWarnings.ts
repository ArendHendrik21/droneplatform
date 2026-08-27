// Maps the exact warning codes this platform actually produces (see
// backend/app/flights/parsers/generic.py, backend/app/geospatial/coverage.py,
// backend/app/flights/normalization/service.py) to customer-readable text.
// An unrecognized code falls back to itself rather than inventing an
// explanation - that would misrepresent a warning this UI hasn't verified.
const KNOWN_WARNING_PREFIXES: [string, string][] = [
  ["route_missing", "No flight route/track was found in the uploaded file."],
  ["field_boundary_missing", "No field boundary was found in the uploaded file."],
  ["timestamps_missing", "The uploaded file did not include flight timestamps, so timing and duration are unavailable."],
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
