import { describe, expect, it, vi, beforeEach } from "vitest";

vi.mock("server-only", () => ({}));

const backendFetchMock = vi.fn();
vi.mock("@/lib/backend", () => ({ backendFetch: (...args: unknown[]) => backendFetchMock(...args) }));

const { listJobFlights } = await import("./jobFlights");

// listJobFlights is a thin wrapper around GET /jobs/{id}/flights (the
// aggregate endpoint - see backend/app/api/v1/jobs.py list_job_flights) and
// GET /jobs/{id}/flight-sources. It used to compose the flight list itself
// via one GET /flights/{id} call per distinct flight_id (N+1) before that
// endpoint existed - this proves it now makes exactly one call per list,
// regardless of how many flights the job has.
describe("listJobFlights", () => {
  beforeEach(() => {
    backendFetchMock.mockReset();
  });

  it("fetches both lists with exactly one backend call each, regardless of flight count", async () => {
    const flightSources = [
      { source_file_id: "s1", flight_id: "flight-a", source_format: "dji_kml" },
      { source_file_id: "s2", flight_id: "flight-b", source_format: "dji_kml" },
      { source_file_id: "s3", flight_id: "flight-c", source_format: "dji_kml" },
    ];
    const flights = [
      { id: "flight-a", source_files: [] },
      { id: "flight-b", source_files: [] },
      { id: "flight-c", source_files: [] },
    ];
    backendFetchMock.mockImplementation(async (path: string) => {
      if (path === "/api/v1/jobs/job-1/flight-sources") return flightSources;
      if (path === "/api/v1/jobs/job-1/flights") return flights;
      throw new Error(`unexpected path ${path}`);
    });

    const result = await listJobFlights("job-1");

    expect(result.flightSources).toEqual(flightSources);
    expect(result.flights).toEqual(flights);
    expect(backendFetchMock).toHaveBeenCalledTimes(2);
    expect(backendFetchMock).toHaveBeenCalledWith("/api/v1/jobs/job-1/flight-sources");
    expect(backendFetchMock).toHaveBeenCalledWith("/api/v1/jobs/job-1/flights");
  });

  it("returns empty lists for a job with nothing uploaded yet", async () => {
    backendFetchMock.mockResolvedValue([]);
    const result = await listJobFlights("job-1");
    expect(result.flightSources).toEqual([]);
    expect(result.flights).toEqual([]);
  });
});
