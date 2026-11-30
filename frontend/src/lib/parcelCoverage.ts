import type { FeatureCollection } from "geojson";
import type { ParcelCoverage, ParcelCoverageStatus } from "@/lib/types";

// What the operator should do when no coverage figure can be calculated -
// one sentence per missing piece, never an empty number.
export const STATUS_EXPLANATION: Record<Exclude<ParcelCoverageStatus, "ok">, string> = {
  no_property: "Link a property to this job to compare the flights with the parcel.",
  no_boundary:
    "The linked property has no boundary yet. Draw or import one on the property page (or derive it from a flight).",
  no_application_flights: "No application flights yet - upload the flight logs above.",
};

const WARNING_TEXT: Record<string, string> = {
  outside_spraying_partly_invisible:
    "Some flights only report coverage inside their own field boundary (XAG files carry one), so spraying beyond that boundary is not visible here.",
  flights_without_coverage:
    "Some application flights have no calculated coverage (no route or no spray width in the file) and are not counted.",
  no_flight_coverage: "None of the application flights has calculated coverage, so nothing counts as covered.",
};

export function describeCoverageWarning(code: string): string {
  return WARNING_TEXT[code] ?? code;
}

// Areas in hectares with two decimals: how operators and growers talk about
// a parcel. Below 0.01 ha the figure is shown in m² so a small strip outside
// the parcel does not read as "0.00 ha".
export function formatArea(m2: number | null | undefined): string {
  if (m2 === null || m2 === undefined) return "—";
  if (m2 > 0 && m2 < 100) return `${Math.round(m2)} m²`;
  return `${(m2 / 10_000).toFixed(2)} ha`;
}

export function formatPercentage(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  return `${value.toFixed(1)}%`;
}

export function coverageMap(coverage: ParcelCoverage): FeatureCollection {
  const map = coverage.map as Partial<FeatureCollection>;
  return { type: "FeatureCollection", features: map.features ?? [] };
}

// Flights that put a noticeable part of their spraying outside the parcel,
// largest first - the ones to look at on the flight page.
export function flightsSprayingOutside(coverage: ParcelCoverage, thresholdM2 = 100) {
  return coverage.per_flight
    .filter((f) => f.outside_m2 >= thresholdM2)
    .sort((a, b) => b.outside_m2 - a.outside_m2);
}
