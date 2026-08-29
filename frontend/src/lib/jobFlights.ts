import "server-only";
import { backendFetch } from "@/lib/backend";
import type { FlightDetail, JobFlightSourceSummary } from "@/lib/types";

// There is no single "flights in this job" backend endpoint - a Flight can be
// produced by a primary (KML) source file and enriched by others (ADR 0002),
// so the job-level flight-sources list only carries a flight_id on the entry
// for each flight's primary file. This composes the full picture from
// existing endpoints (GET /jobs/{id}/flight-sources + GET /flights/{id} per
// distinct flight) rather than adding a new backend endpoint for it.
export async function listJobFlights(jobId: string): Promise<{
  flightSources: JobFlightSourceSummary[];
  flights: FlightDetail[];
}> {
  const flightSources = await backendFetch<JobFlightSourceSummary[]>(
    `/api/v1/jobs/${jobId}/flight-sources`
  );

  const flightIds = [...new Set(flightSources.map((fs) => fs.flight_id).filter((id): id is string => Boolean(id)))];

  const flights = await Promise.all(
    flightIds.map((id) => backendFetch<FlightDetail>(`/api/v1/flights/${id}`))
  );

  return { flightSources, flights };
}
