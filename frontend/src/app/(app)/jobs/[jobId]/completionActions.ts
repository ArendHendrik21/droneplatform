"use server";

import { revalidatePath } from "next/cache";
import { backendFetch, BackendError } from "@/lib/backend";

export type CompletionFormState = { error: string | null };

function errorMessage(error: unknown): string {
  if (error instanceof BackendError) {
    const detail = (error.body as { detail?: unknown } | null)?.detail;
    if (typeof detail === "string") return detail;
    if (detail && typeof detail === "object" && "message" in detail) {
      return String((detail as { message: unknown }).message);
    }
    if (error.status === 422) return "Fill in the reason";
    return `Request failed (${error.status})`;
  }
  return error instanceof Error ? error.message : "Something went wrong";
}

async function post(jobId: string, path: string, body: unknown): Promise<CompletionFormState> {
  try {
    await backendFetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    revalidatePath(`/jobs/${jobId}`);
    revalidatePath("/jobs");
    return { error: null };
  } catch (error) {
    // The open points may have changed since the page was loaded.
    revalidatePath(`/jobs/${jobId}`);
    return { error: errorMessage(error) };
  }
}

export async function completeJob(
  jobId: string,
  _prev: CompletionFormState,
  formData: FormData
): Promise<CompletionFormState> {
  const acknowledged = formData.getAll("acknowledged").map(String);
  const note = String(formData.get("note") ?? "").trim() || null;
  return post(jobId, `/api/v1/jobs/${jobId}/complete`, { acknowledged, note });
}

export async function reopenJob(
  jobId: string,
  _prev: CompletionFormState,
  formData: FormData
): Promise<CompletionFormState> {
  const reason = String(formData.get("reason") ?? "").trim();
  if (!reason) return { error: "Say why the job is reopened" };
  return post(jobId, `/api/v1/jobs/${jobId}/reopen`, { reason });
}
