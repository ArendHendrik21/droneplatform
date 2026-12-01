"use server";

import { revalidatePath } from "next/cache";
import { backendFetch, BackendError } from "@/lib/backend";
import { createClient } from "@/lib/supabase/server";

export type PhotoFormState = { error: string | null; done?: number };

export async function uploadObservationPhoto(
  jobId: string,
  observationId: string,
  prev: PhotoFormState,
  formData: FormData
): Promise<PhotoFormState> {
  const files = formData.getAll("file").filter((f): f is File => f instanceof File && f.size > 0);
  if (files.length === 0) return { error: "Choose a photo" };
  const caption = String(formData.get("caption") ?? "").trim();
  const supabase = await createClient();
  const {
    data: { session },
  } = await supabase.auth.getSession();
  if (!session) return { error: "Not authenticated." };
  const errors: string[] = [];
  for (const file of files) {
    const form = new FormData();
    form.set("file", file);
    if (caption) form.set("caption", caption);
    const response = await fetch(`${process.env.BACKEND_API_URL}/api/v1/observations/${observationId}/photos`, {
      method: "POST",
      headers: { Authorization: `Bearer ${session.access_token}` },
      body: form,
    });
    if (!response.ok) {
      const body = await response.json().catch(() => null);
      const detail = typeof body?.detail === "string" ? body.detail : `Upload failed (${response.status})`;
      errors.push(files.length > 1 ? `${file.name}: ${detail}` : detail);
    }
  }
  revalidatePath(`/jobs/${jobId}`);
  return { error: errors.length ? errors.join("\n") : null, done: (prev.done ?? 0) + 1 };
}

export async function withdrawObservationPhoto(
  jobId: string,
  photoId: string,
  _prev: PhotoFormState,
  formData: FormData
): Promise<PhotoFormState> {
  const reason = String(formData.get("reason") ?? "").trim();
  if (!reason) return { error: "Say why the photo is withdrawn" };
  try {
    await backendFetch(`/api/v1/observation-photos/${photoId}/withdraw`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reason }),
    });
  } catch (error) {
    if (error instanceof BackendError) return { error: `Request failed (${error.status})` };
    return { error: "Something went wrong" };
  }
  revalidatePath(`/jobs/${jobId}`);
  return { error: null };
}
