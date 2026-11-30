"use server";

import { revalidatePath } from "next/cache";
import { backendFetch, BackendError } from "@/lib/backend";

export type DocumentFormState = { error: string | null; saved: boolean };

function errorMessage(error: unknown): string {
  if (error instanceof BackendError) {
    const detail = (error.body as { detail?: unknown } | null)?.detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) {
      return detail
        .map((d: { loc?: unknown[]; msg?: string }) => {
          const where = Array.isArray(d.loc) ? d.loc.filter((p) => typeof p !== "string" || p !== "body").join(".") : "";
          return where ? `${where}: ${d.msg}` : d.msg;
        })
        .join("; ");
    }
    return `Request failed (${error.status})`;
  }
  return error instanceof Error ? error.message : "Something went wrong";
}

async function call(jobId: string, path: string, body?: unknown, method = "POST"): Promise<string | null> {
  try {
    await backendFetch(path, {
      method,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    revalidatePath(`/jobs/${jobId}`);
    return null;
  } catch (error) {
    return errorMessage(error);
  }
}

function linesFrom(formData: FormData): unknown[] {
  return JSON.parse(String(formData.get("lines_json") ?? "[]"));
}

function optional(formData: FormData, name: string): string | null {
  const value = String(formData.get(name) ?? "").trim();
  return value || null;
}

export async function createQuote(jobId: string): Promise<string | null> {
  return call(jobId, `/api/v1/jobs/${jobId}/quotes`, { lines: [] });
}

export async function saveQuote(
  jobId: string,
  quoteId: string,
  _prev: DocumentFormState,
  formData: FormData
): Promise<DocumentFormState> {
  const error = await call(
    jobId,
    `/api/v1/quotes/${quoteId}`,
    {
      lines: linesFrom(formData),
      valid_until: optional(formData, "valid_until"),
      terms: optional(formData, "terms"),
      notes: optional(formData, "notes"),
    },
    "PUT"
  );
  // "Save and mark as sent": one submit, so what is sent is what was on screen.
  if (error === null && formData.get("then") === "send") {
    const sendError = await call(jobId, `/api/v1/quotes/${quoteId}/send`);
    return { error: sendError, saved: true };
  }
  return { error, saved: error === null };
}

export async function sendQuote(jobId: string, quoteId: string): Promise<string | null> {
  return call(jobId, `/api/v1/quotes/${quoteId}/send`);
}

export async function decideQuote(
  jobId: string,
  quoteId: string,
  decision: "accepted" | "declined" | "cancelled"
): Promise<string | null> {
  return call(jobId, `/api/v1/quotes/${quoteId}/decision`, { decision });
}

export async function skipQuote(jobId: string, _prev: DocumentFormState, formData: FormData): Promise<DocumentFormState> {
  const reason = optional(formData, "reason");
  if (!reason) return { error: "Say why this job has no quote", saved: false };
  const error = await call(jobId, `/api/v1/jobs/${jobId}/quote-skip`, { reason }, "PUT");
  return { error, saved: error === null };
}

export async function unskipQuote(jobId: string): Promise<string | null> {
  return call(jobId, `/api/v1/jobs/${jobId}/quote-skip`, undefined, "DELETE");
}

export async function createInvoice(
  jobId: string,
  startFrom: "quoted" | "executed" | "manual"
): Promise<string | null> {
  return call(jobId, `/api/v1/jobs/${jobId}/invoices`, { start_from: startFrom });
}

export async function saveInvoice(
  jobId: string,
  invoiceId: string,
  _prev: DocumentFormState,
  formData: FormData
): Promise<DocumentFormState> {
  const error = await call(
    jobId,
    `/api/v1/invoices/${invoiceId}`,
    { lines: linesFrom(formData), notes: optional(formData, "notes") },
    "PUT"
  );
  if (error === null && formData.get("then") === "issue") {
    const issueError = await call(jobId, `/api/v1/invoices/${invoiceId}/issue`);
    return { error: issueError, saved: true };
  }
  return { error, saved: error === null };
}

export async function issueInvoice(jobId: string, invoiceId: string): Promise<string | null> {
  return call(jobId, `/api/v1/invoices/${invoiceId}/issue`);
}

export async function markInvoicePaid(jobId: string, invoiceId: string): Promise<string | null> {
  return call(jobId, `/api/v1/invoices/${invoiceId}/paid`);
}

export async function cancelInvoice(jobId: string, invoiceId: string): Promise<string | null> {
  return call(jobId, `/api/v1/invoices/${invoiceId}/cancel`);
}

export async function creditInvoice(jobId: string, invoiceId: string): Promise<string | null> {
  return call(jobId, `/api/v1/invoices/${invoiceId}/credit`);
}
