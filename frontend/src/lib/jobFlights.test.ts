import { describe, expect, it, vi, beforeEach } from "vitest";

vi.mock("server-only", () => ({}));

const backendFetchMock = vi.fn();
vi.mock("@/lib/backend", () => ({ backendFetch: (...args: unknown[]) => backendFetchMock(...args) }));

const { listJobFlights } = await import("./jobFlights");

describe("listJobFlights", () => {
  beforeEach(() => {
    backendFetchMock.mockReset();
  });

  it("fetches each distinct flight exactly once, ignoring files with no flight yet", async () => {
    backendFetchMock.mockImplementation(async (path: string) => {
      if (path === "/api/v1/jobs/job-1/flight-sources") {
        return [
          { source_file_id: "s1", flight_id: "flight-a", source_format: "dji_kml" },
          { source_file_id: "s2", flight_id: "flight-a", source_format: "dji_kml" }, // same flight twice
          { source_file_id: "s3", flight_id: null, source_format: "dji_xlsx" }, // enrichment file, no flight
          { source_file_id: "s4", flight_id: "flight-b", source_format: "dji_kml" },
        ];
      }
      if (path === "/api/v1/flights/flight-a") return { id: "flight-a" };
      if (path === "/api/v1/flights/flight-b") return { id: "flight-b" };
      throw new Error(`unexpected path ${path}`);
    });

    const { flights, flightSources } = await listJobFlights("job-1");

    expect(flightSources).toHaveLength(4);
    expect(flights.map((f) => f.id).sort()).toEqual(["flight-a", "flight-b"]);
    // flight-a's file is referenced by two rows but must only be fetched once.
    expect(backendFetchMock).toHaveBeenCalledTimes(3); // 1 list call + 2 distinct flights
  });

  it("returns no flights when nothing has resolved to one yet", async () => {
    backendFetchMock.mockResolvedValue([
      { source_file_id: "s1", flight_id: null, source_format: "unknown" },
    ]);

    const { flights } = await listJobFlights("job-1");
    expect(flights).toEqual([]);
  });
});
