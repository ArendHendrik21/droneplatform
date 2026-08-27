"use server";

import { revalidatePath } from "next/cache";
import { createClient } from "@/lib/supabase/server";
import type { FlightUploadResponse } from "@/lib/types";

export type UploadState = {
  error: string | null;
  warnings: string[];
};

export async function uploadFlight(
  jobId: string,
  _prevState: UploadState,
  formData: FormData
): Promise<UploadState> {
  const file = formData.get("file");
  if (!(file instanceof File) || file.size === 0) {
    return { error: "Choose a KML or KMZ file to upload.", warnings: [] };
  }

  const supabase = await createClient();
  const {
    data: { session },
  } = await supabase.auth.getSession();
  if (!session) {
    return { error: "Not authenticated.", warnings: [] };
  }

  const uploadForm = new FormData();
  uploadForm.set("job_id", jobId);
  uploadForm.set("file", file);

  const baseUrl = process.env.BACKEND_API_URL!;
  const response = await fetch(`${baseUrl}/api/v1/flights/upload`, {
    method: "POST",
    headers: { Authorization: `Bearer ${session.access_token}` },
    body: uploadForm,
  });

  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail =
      typeof body?.detail === "string" ? body.detail : (body?.detail?.message ?? "Upload failed.");
    return { error: detail, warnings: [] };
  }

  const result = (await response.json()) as FlightUploadResponse;
  revalidatePath(`/jobs/${jobId}`);
  return { error: null, warnings: result.warnings.map((w) => w.message) };
}
