import { describe, expect, it } from "vitest";
import { dayRange, formatLiters, headline } from "./intake";
import type { IntakeSummary } from "./types";

function summary(
  overrides: Partial<IntakeSummary>,
  flights = 0,
): IntakeSummary {
  return {
    job_id: "j",
    since: "2026-12-01T08:00:00Z",
    done: true,
    files: [],
    flights: {
      count: flights,
      application: flights,
      reconnaissance: 0,
      other: 0,
      first_day: null,
      last_day: null,
      days_from_file_names: false,
      aircraft: [],
      products: [],
      volume_liters: null,
      flights_without_volume: flights,
      flight_ids: [],
    },
    coverage: {
      status: "no_boundary",
      parcel_area_m2: null,
      covered_m2: null,
      coverage_percentage: null,
    },
    open_points: [],
    ...overrides,
  };
}

describe("headline", () => {
  it("counts files while reading and flights when done", () => {
    const files = [
      {
        id: "1",
        original_filename: "a.kml",
        status: "succeeded",
        message: null,
      },
      { id: "2", original_filename: "b.kml", status: "running", message: null },
      { id: "3", original_filename: "c.kml", status: "pending", message: null },
    ];
    expect(headline(summary({ done: false, files }))).toBe(
      "Reading 1 of 3 files…",
    );
    expect(headline(summary({ files: files.slice(0, 1) }, 8))).toBe(
      "8 flights read",
    );
    expect(headline(summary({ files: files.slice(0, 1) }, 1))).toBe(
      "1 flight read",
    );
    expect(headline(summary({ files: files.slice(0, 1) }))).toBe(
      "No flights could be read",
    );
  });
});

describe("dayRange and formatLiters", () => {
  it("formats one day or a range, and litres", () => {
    const f = (d: string) => d.slice(5);
    expect(dayRange("2026-05-12", "2026-05-12", f)).toBe("05-12");
    expect(dayRange("2026-05-12", "2026-05-14", f)).toBe("05-12 – 05-14");
    expect(dayRange(null, null, f)).toBeNull();
    expect(formatLiters(312.44)).toBe("312.4 l");
  });
});
