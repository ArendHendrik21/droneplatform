"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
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

async function uploadOne(
  baseUrl: string,
  token: string,
  jobId: string,
  file: File
): Promise<{ error: string | null; warnings: string[] }> {
  const uploadForm = new FormData();
  uploadForm.set("job_id", jobId);
  uploadForm.set("file", file);
  const response = await fetch(`${baseUrl}/api/v1/flights/upload`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}` },
    body: uploadForm,
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail =
      typeof body?.detail === "string" ? body.detail : (body?.detail?.message ?? "Upload failed.");
    return { error: detail, warnings: [] };
  }
  const result = (await response.json()) as FlightUploadResponse;
  return { error: null, warnings: result.warnings.map((w) => w.message) };
}

// One or more flight files. When at least one was accepted, the operator
// goes to the intake summary of this upload (docs/adr/0014-intake-summary.md);
// files that were refused are listed there by name.
export async function uploadFlight(
  jobId: string,
  _prevState: UploadState,
  formData: FormData
): Promise<UploadState> {
  const files = formData.getAll("file").filter((f): f is File => f instanceof File && f.size > 0);
  if (files.length === 0) {
    return { error: "Choose a file to upload.", warnings: [] };
  }

  const supabase = await createClient();
  const {
    data: { session },
  } = await supabase.auth.getSession();
  if (!session) {
    return { error: "Not authenticated.", warnings: [] };
  }

  // A second earlier than the first upload, so clock rounding never drops a file.
  const since = new Date(Date.now() - 1000).toISOString();
  const baseUrl = process.env.BACKEND_API_URL!;
  const refused: string[] = [];
  const warnings: string[] = [];
  let accepted = 0;
  for (const file of files) {
    const result = await uploadOne(baseUrl, session.access_token, jobId, file);
    if (result.error) {
      refused.push(files.length > 1 ? `${file.name}: ${result.error}` : result.error);
    } else {
      accepted += 1;
      warnings.push(...result.warnings.map((w) => (files.length > 1 ? `${file.name}: ${w}` : w)));
    }
  }

  revalidatePath(`/jobs/${jobId}`);
  if (accepted === 0) {
    return { error: refused.join("\n"), warnings };
  }
  const query = new URLSearchParams({ since });
  for (const line of refused) query.append("refused", line);
  redirect(`/jobs/${jobId}/intake?${query.toString()}`);
}
