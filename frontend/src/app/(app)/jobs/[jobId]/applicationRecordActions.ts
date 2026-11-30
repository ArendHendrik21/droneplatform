"use server";

import { revalidatePath } from "next/cache";
import { backendFetch, BackendError } from "@/lib/backend";
import { recordPayloadFromForm } from "@/lib/applicationRecords";
import type { ApplicationRecord } from "@/lib/types";

export type RecordFormState = {
  error: string | null;
  notes: string[];
  saved: boolean;
};

// FastAPI returns validation errors as a list of {loc, msg}; turn them into
// one readable line instead of showing raw JSON.
function errorMessage(error: unknown): string {
  if (error instanceof BackendError) {
    const detail = (error.body as { detail?: unknown } | null)?.detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) {
      return detail
        .map((d: { loc?: unknown[]; msg?: string }) => {
          const field = Array.isArray(d.loc) ? d.loc[d.loc.length - 1] : null;
          return field ? `${field}: ${d.msg}` : d.msg;
        })
        .join("; ");
    }
    return `Request failed (${error.status})`;
  }
  return error instanceof Error ? error.message : "Something went wrong";
}

export async function createApplicationRecord(
  jobId: string,
  _prev: RecordFormState,
  formData: FormData
): Promise<RecordFormState> {
  try {
    const payload = recordPayloadFromForm(formData, { onlyChanged: false });
    const prefill = formData.get("prefill_from_flights") === "on";
    const created = await backendFetch<ApplicationRecord>(`/api/v1/jobs/${jobId}/application-records`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...payload, prefill_from_flights: prefill }),
    });
    revalidatePath(`/jobs/${jobId}`);
    return { error: null, notes: created.prefill_notes, saved: true };
  } catch (error) {
    return { error: errorMessage(error), notes: [], saved: false };
  }
}

export async function updateApplicationRecord(
  jobId: string,
  recordId: string,
  _prev: RecordFormState,
  formData: FormData
): Promise<RecordFormState> {
  try {
    const payload = recordPayloadFromForm(formData, { onlyChanged: true });
    if (Object.keys(payload).length === 0) {
      return { error: null, notes: ["Nothing changed"], saved: false };
    }
    await backendFetch(`/api/v1/application-records/${recordId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    revalidatePath(`/jobs/${jobId}`);
    return { error: null, notes: [], saved: true };
  } catch (error) {
    return { error: errorMessage(error), notes: [], saved: false };
  }
}

export async function voidApplicationRecord(
  jobId: string,
  recordId: string,
  _prev: RecordFormState,
  formData: FormData
): Promise<RecordFormState> {
  const reason = String(formData.get("reason") ?? "").trim();
  if (reason.length < 3) {
    return { error: "Give a reason (at least 3 characters)", notes: [], saved: false };
  }
  try {
    await backendFetch(`/api/v1/application-records/${recordId}/void`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reason }),
    });
    revalidatePath(`/jobs/${jobId}`);
    return { error: null, notes: [], saved: true };
  } catch (error) {
    return { error: errorMessage(error), notes: [], saved: false };
  }
}
