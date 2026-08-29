import "server-only";
import { backendFetch } from "@/lib/backend";
import type { JobFlightSourceSummary, JobFlightSummary } from "@/lib/types";

// Backed by GET /jobs/{id}/flights, the aggregate endpoint that returns every
// Flight in a job together with its own source files in one backend call
// (see that endpoint's docstring in backend/app/api/v1/jobs.py for why it
// exists - it replaces an earlier version of this helper that fetched each
// flight individually via GET /flights/{id}, one request per flight).
export async function listJobFlights(jobId: string): Promise<{
  flightSources: JobFlightSourceSummary[];
  flights: JobFlightSummary[];
}> {
  const [flightSources, flights] = await Promise.all([
    backendFetch<JobFlightSourceSummary[]>(`/api/v1/jobs/${jobId}/flight-sources`),
    backendFetch<JobFlightSummary[]>(`/api/v1/jobs/${jobId}/flights`),
  ]);

  return { flightSources, flights };
}
