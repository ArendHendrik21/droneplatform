import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { JobAircraft, JobAircraftOverview } from "@/lib/types";
import AircraftSection from "./AircraftSection";

function aircraft(overrides: Partial<JobAircraft> = {}): JobAircraft {
  return {
    key: "dji:SN-A",
    manufacturer: "DJI",
    model: "Agras T50",
    identifier: "SN-A",
    nicknames: ["T50-01"],
    pilot_names: ["Marco"],
    flight_ids: ["f-1", "f-2"],
    application_flight_count: 2,
    reconnaissance_flight_count: 0,
    duration_seconds: 900,
    duration_unknown_flight_count: 0,
    application_volume_liters: 76.7,
    volume_unknown_flight_count: 0,
    covered_area_m2: 41_000,
    area_unknown_flight_count: 0,
    ...overrides,
  };
}

const overview: JobAircraftOverview = {
  aircraft: [
    aircraft(),
    aircraft({
      key: "dji:SN-B",
      identifier: "SN-B",
      nicknames: [],
      flight_ids: ["f-3"],
      application_flight_count: 1,
      application_volume_liters: null,
      volume_unknown_flight_count: 1,
    }),
  ],
  unidentified_flight_ids: [],
  concurrent_flights: [
    {
      flight_a_id: "f-1",
      flight_b_id: "f-3",
      aircraft_a_key: "dji:SN-A",
      aircraft_b_key: "dji:SN-B",
      time_basis: "file_name",
      overlap_seconds: 300,
      shared_pilot_name: "Marco",
    },
  ],
  incomparable_pair_count: 0,
  signals: ["same_pilot_concurrent_aircraft"],
};

describe("AircraftSection", () => {
  it("shows each aircraft with its figures and the overlap signal", () => {
    render(<AircraftSection overview={overview} />);
    expect(screen.getByText("2 aircraft flew this job · flights of different aircraft overlapped 1 time")).toBeInTheDocument();
    expect(screen.getByText("T50-01")).toBeInTheDocument();
    // No nickname: the model is the label, the serial stays visible.
    expect(screen.getByText("Agras T50")).toBeInTheDocument();
    expect(screen.getByText("DJI Agras T50 · serial SN-B")).toBeInTheDocument();
    expect(screen.getByText("15.0 min · 76.7 L · 4.10 ha flown")).toBeInTheDocument();
    // Missing volume is "unknown", not 0 L.
    expect(screen.getByText(/volume unknown/)).toBeInTheDocument();
    expect(screen.queryByText(/0\.0 L/)).not.toBeInTheDocument();
    expect(screen.getByText(/Marco is listed as pilot on flights of different aircraft/)).toBeInTheDocument();
    expect(screen.getByText(/time zone is not confirmed/)).toBeInTheDocument();
  });

  it("never says the operation was allowed or not", () => {
    render(<AircraftSection overview={overview} />);
    expect(screen.getByText(/Check that your operational authorisation covers/)).toBeInTheDocument();
    expect(screen.queryByText(/not allowed|illegal|permitted/i)).not.toBeInTheDocument();
  });

  it("renders nothing for a job flown by one aircraft", () => {
    const { container } = render(
      <AircraftSection overview={{ ...overview, aircraft: [aircraft()], concurrent_flights: [], signals: [] }} />
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("names flights that could not be assigned to an aircraft", () => {
    render(
      <AircraftSection
        overview={{
          ...overview,
          aircraft: [aircraft()],
          concurrent_flights: [],
          unidentified_flight_ids: ["f-9"],
          signals: ["unidentified_aircraft"],
        }}
      />
    );
    expect(screen.getByText(/1 flight has no aircraft serial in the file/)).toBeInTheDocument();
    expect(screen.queryByText(/time zone is not confirmed/)).not.toBeInTheDocument();
  });
});
