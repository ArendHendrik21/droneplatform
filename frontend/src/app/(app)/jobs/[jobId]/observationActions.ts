"use server";

import { revalidatePath } from "next/cache";
import { backendFetch, BackendError } from "@/lib/backend";
import { observationPayloadFromForm } from "@/lib/observations";
import type { Observation } from "@/lib/types";

export type ObservationFormState = { error: string | null; savedId: string | null };

function errorMessage(error: unknown): string {
  if (error instanceof BackendError) {
    const detail = (error.body as { detail?: unknown } | null)?.detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) return detail.map((d: { msg?: string }) => d.msg).join("; ");
    return `Request failed (${error.status})`;
  }
  return error instanceof Error ? error.message : "Something went wrong";
}

export async function recordObservation(
  jobId: string,
  propertyId: string,
  _prev: ObservationFormState,
  formData: FormData
): Promise<ObservationFormState> {
  try {
    const payload = observationPayloadFromForm(formData, { propertyId, jobId });
    const saved = await backendFetch<Observation>("/api/v1/observations", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    revalidatePath(`/jobs/${jobId}`);
    return { error: null, savedId: saved.id };
  } catch (error) {
    return { error: errorMessage(error), savedId: null };
  }
}

export async function reviewObservation(
  jobId: string,
  observationId: string,
  decision: "accepted" | "rejected"
): Promise<void> {
  await backendFetch(`/api/v1/observations/${observationId}/review`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ decision }),
  });
  revalidatePath(`/jobs/${jobId}`);
}
