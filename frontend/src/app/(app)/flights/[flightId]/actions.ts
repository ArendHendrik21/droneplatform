"use server";

import { revalidatePath } from "next/cache";
import { createClient } from "@/lib/supabase/server";
import { backendFetch } from "@/lib/backend";
import type { FlightReprocessResponse } from "@/lib/types";

// Promotes this flight's own field boundary (FLIGHT_DATA_SPEC.md §7) into a
// new version of the Job's Property boundary (docs/adr/0004-property-boundary.md
// §4 "derived_from_flight") - only ever called from a button shown when both
// exist (flight.has_field_boundary && job.property_id), so no state machine
// like reprocessFlight's is needed here.
export async function applyFlightBoundaryToProperty(
  flightId: string,
  propertyId: string
): Promise<void> {
  await backendFetch(`/api/v1/properties/${propertyId}/boundary/derive-from-flight`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ flight_id: flightId }),
  });
  revalidatePath(`/properties/${propertyId}`);
  revalidatePath(`/flights/${flightId}`);
}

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
  return startProcessingRun(`/api/v1/flights/${flightId}/reprocess`, { method: "POST" }, "Reprocessing failed.");
}

// PUT /flights/{flight_id}/flight-type (backend/app/api/v1/flights.py
// set_flight_type): the operator's application/reconnaissance choice, applied
// through a reprocess - so it returns the same run state as reprocessFlight.
export async function setFlightType(
  flightId: string,
  _prevState: ReprocessState,
  formData: FormData
): Promise<ReprocessState> {
  const flightType = String(formData.get("flight_type") ?? "");
  if (flightType !== "application" && flightType !== "reconnaissance") {
    return { error: "Choose application or reconnaissance.", runId: null, status: null };
  }
  return startProcessingRun(
    `/api/v1/flights/${flightId}/flight-type`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ flight_type: flightType }),
    },
    "Changing the flight type failed."
  );
}

async function startProcessingRun(path: string, init: RequestInit, failure: string): Promise<ReprocessState> {
  const supabase = await createClient();
  const {
    data: { session },
  } = await supabase.auth.getSession();
  if (!session) {
    return { error: "Not authenticated.", runId: null, status: null };
  }

  const baseUrl = process.env.BACKEND_API_URL!;
  const response = await fetch(`${baseUrl}${path}`, {
    ...init,
    headers: { ...(init.headers as Record<string, string> | undefined), Authorization: `Bearer ${session.access_token}` },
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
    const detail = typeof body?.detail === "string" ? body.detail : (body?.detail?.message ?? failure);
    return { error: detail, runId: null, status: null };
  }

  const result = (await response.json()) as FlightReprocessResponse;
  revalidatePath(`/flights/${result.flight_id}`);
  return { error: null, runId: result.processing_run.id, status: result.processing_run.status };
}
