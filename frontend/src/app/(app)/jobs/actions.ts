"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { backendFetch } from "@/lib/backend";
import type { Job } from "@/lib/types";

export async function createJob(formData: FormData) {
  const reference = String(formData.get("reference") ?? "").trim();
  if (!reference) {
    throw new Error("Reference is required");
  }

  const job = await backendFetch<Job>("/api/v1/jobs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ reference }),
  });

  revalidatePath("/jobs");
  redirect(`/jobs/${job.id}`);
}
