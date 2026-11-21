import { describe, expect, it } from "vitest";
import {
  coverageMap,
  describeCoverageWarning,
  flightsSprayingOutside,
  formatArea,
  formatPercentage,
} from "./parcelCoverage";
import type { ParcelCoverage } from "./types";

function coverage(overrides: Partial<ParcelCoverage> = {}): ParcelCoverage {
  return {
    status: "ok",
    property_id: "prop-1",
    boundary_id: "b-1",
    boundary_version: 2,
    boundary_source: "imported",
    application_flight_count: 3,
    other_flight_count: 0,
    parcel_area_m2: 153_709,
    covered_m2: 150_000,
    coverage_percentage: 97.587,
    uncovered_m2: 3_709,
    sprayed_outside_m2: 42,
    overlap_m2: 1_200,
    calculation_crs: "EPSG:32631",
    algorithm_version: 1,
    per_flight: [
      { flight_id: "a", inside_m2: 50_000, outside_m2: 20 },
      { flight_id: "b", inside_m2: 50_000, outside_m2: 900 },
      { flight_id: "c", inside_m2: 50_000, outside_m2: 300 },
    ],
    flights_without_coverage: [],
    warnings: [],
    map: { type: "FeatureCollection", features: [] },
    ...overrides,
  };
}

describe("formatArea", () => {
  it("shows hectares with two decimals", () => {
    expect(formatArea(153_709)).toBe("15.37 ha");
    expect(formatArea(0)).toBe("0.00 ha");
  });
  it("shows small areas in m² instead of 0.00 ha", () => {
    expect(formatArea(42.4)).toBe("42 m²");
  });
  it("shows a dash when there is no figure", () => {
    expect(formatArea(null)).toBe("—");
  });
});

describe("formatPercentage", () => {
  it("rounds to one decimal", () => {
    expect(formatPercentage(97.587)).toBe("97.6%");
    expect(formatPercentage(null)).toBe("—");
  });
});

describe("flightsSprayingOutside", () => {
  it("keeps flights above the threshold, largest first", () => {
    expect(flightsSprayingOutside(coverage()).map((f) => f.flight_id)).toEqual(["b", "c"]);
  });
});

describe("describeCoverageWarning", () => {
  it("explains known codes and falls back to the code itself", () => {
    expect(describeCoverageWarning("outside_spraying_partly_invisible")).toMatch(/own field boundary/);
    expect(describeCoverageWarning("something_new")).toBe("something_new");
  });
});

describe("coverageMap", () => {
  it("returns an empty collection when the API sent no map", () => {
    expect(coverageMap(coverage({ map: {} })).features).toEqual([]);
  });
});
