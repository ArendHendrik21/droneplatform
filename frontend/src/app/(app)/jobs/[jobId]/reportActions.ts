"use server";

import { revalidatePath } from "next/cache";
import { backendFetch, BackendError } from "@/lib/backend";
import { reportPayloadFromForm } from "@/lib/reports";
import type { CustomerReportSummary } from "@/lib/types";

export type ReportFormState = { error: string | null; requestedVersion: number | null };

function errorMessage(error: unknown): string {
  if (error instanceof BackendError) {
    const detail = (error.body as { detail?: unknown } | null)?.detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) return detail.map((d: { msg?: string }) => d.msg).join("; ");
    return `Request failed (${error.status})`;
  }
  return error instanceof Error ? error.message : "Something went wrong";
}

// Requests a new report version. Generation runs in the background
// (ProcessingRun "report_generate"); the section polls until it is ready.
export async function createCustomerReport(
  jobId: string,
  _prev: ReportFormState,
  formData: FormData
): Promise<ReportFormState> {
  try {
    const created = await backendFetch<CustomerReportSummary>(`/api/v1/jobs/${jobId}/reports`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(reportPayloadFromForm(formData)),
    });
    revalidatePath(`/jobs/${jobId}`);
    return { error: null, requestedVersion: created.version };
  } catch (error) {
    return { error: errorMessage(error), requestedVersion: null };
  }
}
