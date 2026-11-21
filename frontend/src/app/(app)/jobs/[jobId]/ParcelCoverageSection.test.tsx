import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { ParcelCoverage } from "@/lib/types";

// MapLibre needs WebGL; the map itself is covered by mapLayers tests.
vi.mock("@/components/FlightMap", () => ({ default: () => <div data-testid="map" /> }));

const { default: ParcelCoverageSection } = await import("./ParcelCoverageSection");

const base: ParcelCoverage = {
  status: "ok",
  property_id: "prop-1",
  boundary_id: "b-1",
  boundary_version: 1,
  boundary_source: "imported",
  application_flight_count: 7,
  other_flight_count: 0,
  parcel_area_m2: 153_709,
  covered_m2: 134_000,
  coverage_percentage: 87.18,
  uncovered_m2: 19_709,
  sprayed_outside_m2: 0,
  overlap_m2: 850,
  calculation_crs: "EPSG:32631",
  algorithm_version: 1,
  per_flight: [{ flight_id: "f-1", inside_m2: 20_000, outside_m2: 1_200 }],
  flights_without_coverage: [],
  warnings: ["outside_spraying_partly_invisible"],
  map: { type: "FeatureCollection", features: [] },
};

describe("ParcelCoverageSection", () => {
  it("shows the calculated figures, warnings and the flights spraying outside", () => {
    render(<ParcelCoverageSection coverage={base} />);
    expect(screen.getByText("15.37 ha")).toBeInTheDocument();
    expect(screen.getByText("87.2%")).toBeInTheDocument();
    expect(screen.getByText("1.97 ha")).toBeInTheDocument();
    expect(screen.getByText(/own field boundary/)).toBeInTheDocument();
    expect(screen.getByText(/0.12 ha outside/)).toBeInTheDocument();
    expect(screen.getByTestId("map")).toBeInTheDocument();
    expect(screen.getByText(/7 application flights/)).toBeInTheDocument();
  });

  it("tells the operator what is missing instead of showing empty numbers", () => {
    render(<ParcelCoverageSection coverage={{ ...base, status: "no_boundary" }} />);
    expect(screen.getByText(/has no boundary yet/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Go to the property/ })).toHaveAttribute(
      "href",
      "/properties/prop-1"
    );
    expect(screen.queryByTestId("map")).not.toBeInTheDocument();
  });
});
