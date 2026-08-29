"use server";

import { revalidatePath } from "next/cache";
import { createClient } from "@/lib/supabase/server";

export type AttachRowState = {
  error: string | null;
};

// Resolves one ambiguous/unmatched row manually via the existing
// POST /flights/source-files/{id}/rows/{row}/attach endpoint
// (backend/app/api/v1/flights.py attach_enrichment_row) - no matching logic
// lives here, only the request itself.
export async function attachRow(
  jobId: string,
  sourceFileId: string,
  rowIndex: number,
  _prevState: AttachRowState,
  formData: FormData
): Promise<AttachRowState> {
  const flightId = String(formData.get("flight_id") ?? "").trim();
  if (!flightId) {
    return { error: "Choose which flight this row belongs to." };
  }

  const supabase = await createClient();
  const {
    data: { session },
  } = await supabase.auth.getSession();
  if (!session) {
    return { error: "Not authenticated." };
  }

  const baseUrl = process.env.BACKEND_API_URL!;
  const response = await fetch(
    `${baseUrl}/api/v1/flights/source-files/${sourceFileId}/rows/${rowIndex}/attach`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${session.access_token}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ flight_id: flightId }),
    }
  );

  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail =
      typeof body?.detail === "string" ? body.detail : (body?.detail?.message ?? "Could not attach this row.");
    return { error: detail };
  }

  revalidatePath(`/jobs/${jobId}/sources/${sourceFileId}`);
  revalidatePath(`/jobs/${jobId}`);
  return { error: null };
}
