"use server";

import { createClient } from "@/lib/supabase/server";
import type { FlightReprocessResponse } from "@/lib/types";

export type ReprocessState = {
  error: string | null;
  runId: string | null;
  status: string | null;
};

// Triggers the existing POST /flights/{flight_id}/reprocess endpoint
// (backend/app/api/v1/flights.py reprocess_flight) - no processing logic
// lives here, only the request/response translation the rest of the server
// actions in this app already follow (see jobs/[jobId]/actions.ts).
export async function reprocessFlight(
  flightId: string,
  // eslint-disable-next-line @typescript-eslint/no-unused-vars -- required by useActionState's action signature
  _prevState: ReprocessState
): Promise<ReprocessState> {
  const supabase = await createClient();
  const {
    data: { session },
  } = await supabase.auth.getSession();
  if (!session) {
    return { error: "Not authenticated.", runId: null, status: null };
  }

  const baseUrl = process.env.BACKEND_API_URL!;
  const response = await fetch(`${baseUrl}/api/v1/flights/${flightId}/reprocess`, {
    method: "POST",
    headers: { Authorization: `Bearer ${session.access_token}` },
  });

  if (response.status === 409) {
    // A run is already in progress - not an error the operator needs to act
    // on, just reflect the run that's already active so the UI can track it.
    const body = await response.json().catch(() => null);
    const detail = body?.detail as { processing_run_id?: string; status?: string } | undefined;
    return {
      error: null,
      runId: detail?.processing_run_id ?? null,
      status: detail?.status ?? "pending",
    };
  }

  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail =
      typeof body?.detail === "string" ? body.detail : (body?.detail?.message ?? "Reprocessing failed.");
    return { error: detail, runId: null, status: null };
  }

  const result = (await response.json()) as FlightReprocessResponse;
  return { error: null, runId: result.processing_run.id, status: result.processing_run.status };
}
