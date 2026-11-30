"use server";

import { revalidatePath } from "next/cache";
import { backendFetch, BackendError } from "@/lib/backend";
import { createClient } from "@/lib/supabase/server";

export type DocumentFormState = { error: string | null; done?: number };

// Where a document belongs and which page shows it.
export type DocumentTarget = { jobId?: string; customerId?: string; path: string };

const FIELDS = ["kind", "title", "reference", "issued_by", "valid_from", "valid_until", "notes"] as const;

async function postMultipart(path: string, form: FormData): Promise<string | null> {
  const supabase = await createClient();
  const {
    data: { session },
  } = await supabase.auth.getSession();
  if (!session) return "Not authenticated.";
  const response = await fetch(`${process.env.BACKEND_API_URL}${path}`, {
    method: "POST",
    headers: { Authorization: `Bearer ${session.access_token}` },
    body: form,
  });
  if (response.ok) return null;
  const body = await response.json().catch(() => null);
  if (typeof body?.detail === "string") return body.detail;
  if (Array.isArray(body?.detail)) return "Check the fields: title and type are required";
  return `Upload failed (${response.status})`;
}

function fileFrom(formData: FormData): File | null {
  const file = formData.get("file");
  return file instanceof File && file.size > 0 ? file : null;
}

export async function uploadDocument(
  target: DocumentTarget,
  prev: DocumentFormState,
  formData: FormData
): Promise<DocumentFormState> {
  const file = fileFrom(formData);
  if (!file) return { error: "Choose a file" };
  const form = new FormData();
  form.set("file", file);
  if (target.jobId) form.set("job_id", target.jobId);
  if (target.customerId) form.set("customer_id", target.customerId);
  for (const field of FIELDS) {
    const value = String(formData.get(field) ?? "").trim();
    if (value) form.set(field, value);
  }
  const error = await postMultipart("/api/v1/documents", form);
  if (error) return { error };
  revalidatePath(target.path);
  return { error: null, done: (prev.done ?? 0) + 1 };
}

export async function uploadDocumentVersion(
  documentId: string,
  path: string,
  prev: DocumentFormState,
  formData: FormData
): Promise<DocumentFormState> {
  const file = fileFrom(formData);
  if (!file) return { error: "Choose a file" };
  const form = new FormData();
  form.set("file", file);
  for (const field of ["valid_from", "valid_until", "reference"] as const) {
    const value = String(formData.get(field) ?? "").trim();
    if (value) form.set(field, value);
  }
  const error = await postMultipart(`/api/v1/documents/${documentId}/versions`, form);
  if (error) return { error };
  revalidatePath(path);
  return { error: null, done: (prev.done ?? 0) + 1 };
}

export async function withdrawDocument(
  documentId: string,
  path: string,
  _prev: DocumentFormState,
  formData: FormData
): Promise<DocumentFormState> {
  const reason = String(formData.get("reason") ?? "").trim();
  if (!reason) return { error: "Say why the document is withdrawn" };
  try {
    await backendFetch(`/api/v1/documents/${documentId}/withdraw`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reason }),
    });
  } catch (error) {
    if (error instanceof BackendError) {
      const detail = (error.body as { detail?: unknown } | null)?.detail;
      return { error: typeof detail === "string" ? detail : `Request failed (${error.status})` };
    }
    return { error: "Something went wrong" };
  }
  revalidatePath(path);
  return { error: null };
}
