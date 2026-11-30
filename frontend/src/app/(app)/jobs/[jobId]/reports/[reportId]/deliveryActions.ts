"use server";

import { revalidatePath } from "next/cache";
import { backendFetch, BackendError } from "@/lib/backend";
import { deliveryPayloadFromForm } from "@/lib/reportDeliveries";
import type { ReportDeliveryCreated } from "@/lib/types";

export type DeliveryFormState = { error: string | null; linkUrl: string | null; recorded: boolean };

function errorMessage(error: unknown): string {
  if (error instanceof BackendError) {
    const detail = (error.body as { detail?: unknown } | null)?.detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) return detail.map((d: { msg?: string }) => d.msg).join("; ");
    return `Request failed (${error.status})`;
  }
  return error instanceof Error ? error.message : "Something went wrong";
}

// Records a delivery. For a share link the backend returns the link once
// (only its hash is stored), so it is handed straight back to the form.
export async function recordReportDelivery(
  jobId: string,
  reportId: string,
  _prev: DeliveryFormState,
  formData: FormData
): Promise<DeliveryFormState> {
  try {
    const payload = deliveryPayloadFromForm(formData);
    const created = await backendFetch<ReportDeliveryCreated>(`/api/v1/reports/${reportId}/deliveries`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    revalidatePath(`/jobs/${jobId}/reports/${reportId}`);
    return { error: null, linkUrl: created.link_url, recorded: true };
  } catch (error) {
    return { error: errorMessage(error), linkUrl: null, recorded: false };
  }
}

export async function revokeReportLink(jobId: string, reportId: string, deliveryId: string): Promise<void> {
  await backendFetch(`/api/v1/report-deliveries/${deliveryId}/revoke`, { method: "POST" });
  revalidatePath(`/jobs/${jobId}/reports/${reportId}`);
}
