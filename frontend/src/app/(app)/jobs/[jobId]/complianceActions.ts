"use server";

import { revalidatePath } from "next/cache";
import { backendFetch, BackendError } from "@/lib/backend";

export type ComplianceFormState = { error: string | null };

function message(error: unknown): string {
  if (error instanceof BackendError) {
    const detail = (error.body as { detail?: unknown } | null)?.detail;
    if (typeof detail === "string") return detail;
    return `Request failed (${error.status})`;
  }
  return "Something went wrong";
}

async function send(jobId: string, path: string, method: string, body: unknown): Promise<ComplianceFormState> {
  try {
    await backendFetch(path, {
      method,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch (error) {
    return { error: message(error) };
  }
  revalidatePath(`/jobs/${jobId}`);
  return { error: null };
}

// The inputs that decide which rules apply: where the land is (on the
// property), the kind of work (on the job).
export async function setComplianceInputs(
  jobId: string,
  propertyId: string | null,
  _prev: ComplianceFormState,
  formData: FormData
): Promise<ComplianceFormState> {
  const location = String(formData.get("location_code") ?? "");
  const workType = String(formData.get("work_type") ?? "");
  if (propertyId && location) {
    const result = await send(jobId, `/api/v1/properties/${propertyId}`, "PATCH", { location_code: location });
    if (result.error) return result;
  }
  if (workType) {
    return send(jobId, `/api/v1/jobs/${jobId}`, "PATCH", { work_type: workType });
  }
  revalidatePath(`/jobs/${jobId}`);
  return { error: null };
}

export async function recordComplianceStatement(
  jobId: string,
  ruleId: string,
  outcome: "verified" | "not_applicable" | "reopened",
  _prev: ComplianceFormState,
  formData: FormData
): Promise<ComplianceFormState> {
  const note = String(formData.get("note") ?? "").trim() || null;
  const documentId = String(formData.get("document_id") ?? "") || null;
  if (outcome === "verified" && !note && !documentId) return { error: "Choose a document or add a note" };
  if (outcome === "not_applicable" && !note) return { error: "Say why this does not apply" };
  return send(jobId, `/api/v1/jobs/${jobId}/compliance/${encodeURIComponent(ruleId)}`, "POST", {
    outcome,
    note,
    document_id: documentId,
  });
}
