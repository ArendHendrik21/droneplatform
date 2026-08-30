"use server";

import { revalidatePath } from "next/cache";
import { createClient } from "@/lib/supabase/server";
import { backendFetch } from "@/lib/backend";
import type { FlightUploadResponse } from "@/lib/types";

export async function updateJob(jobId: string, formData: FormData) {
  const reference = String(formData.get("reference") ?? "").trim();
  if (!reference) {
    throw new Error("Reference is required");
  }
  const customer_id = String(formData.get("customer_id") ?? "").trim() || null;
  const property_id = String(formData.get("property_id") ?? "").trim() || null;
  const planned_date = String(formData.get("planned_date") ?? "").trim() || null;
  const service_requested = String(formData.get("service_requested") ?? "").trim() || null;
  const notes = String(formData.get("notes") ?? "").trim() || null;

  await backendFetch(`/api/v1/jobs/${jobId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ reference, customer_id, property_id, planned_date, service_requested, notes }),
  });

  revalidatePath(`/jobs/${jobId}`);
  revalidatePath("/jobs");
}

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
    return { error: "Choose a file to upload.", warnings: [] };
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
