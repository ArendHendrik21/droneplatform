import { describe, expect, it } from "vitest";
import { describeFlightTime, describeTotals, flightFigures, formatDuration, jobFlightTotals } from "./flightFigures";
import type { JobFlightSummary } from "./types";

function flight(overrides: Partial<JobFlightSummary> = {}): JobFlightSummary {
  return {
    id: "f",
    flight_type: "application",
    aircraft_manufacturer: "DJI",
    aircraft_model: null,
    aircraft_identifier: null,
    aircraft_nickname: null,
    started_at: null,
    result_dataset_version: 1,
    source_files: [],
    duration_seconds: 461.899,
    application_volume_liters: 38.441,
    covered_area_m2: 21_000,
    filename_timestamp: "2025-10-01T05:34:22",
    ...overrides,
  };
}

describe("flight figures", () => {
  it("shows duration, litres and flown area", () => {
    expect(flightFigures(flight())).toEqual(["7.7 min", "38.4 L", "2.10 ha flown"]);
    expect(flightFigures(flight({ duration_seconds: null, covered_area_m2: null }))).toEqual(["38.4 L"]);
  });

  it("formats long durations in hours", () => {
    expect(formatDuration(9912.64)).toBe("2 h 45 min");
  });

  it("labels a file-name time as unconfirmed and never as the start", () => {
    expect(describeFlightTime(flight())).toBe("2025-10-01 05:34 (from file name, time zone unconfirmed)");
    expect(describeFlightTime(flight({ filename_timestamp: null }))).toBe("Date unknown");
  });
});

describe("job totals", () => {
  it("sums what is there and says what is missing", () => {
    const totals = jobFlightTotals([flight(), flight({ application_volume_liters: null })]);
    expect(totals.litres).toBeCloseTo(38.441);
    expect(describeTotals(totals)).toBe("2 flights · 15.4 min · 38.4 L (1 without volume)");
  });

  it("leaves out a total no flight has", () => {
    expect(describeTotals(jobFlightTotals([flight({ duration_seconds: null, application_volume_liters: null })]))).toBe(
      "1 flight"
    );
  });
});

describe("flightTimeLabel", () => {
  it("marks a file-name time with an asterisk instead of repeating the caveat", async () => {
    const { flightTimeLabel } = await import("./flightFigures");
    const base = { started_at: null, filename_timestamp: "2026-05-12T14:30:00" } as Parameters<typeof flightTimeLabel>[0];
    expect(flightTimeLabel(base)).toEqual({ text: "2026-05-12 14:30 *", fromFileName: true });
    expect(flightTimeLabel({ ...base, filename_timestamp: null })).toEqual({ text: "Date unknown", fromFileName: false });
  });
});
