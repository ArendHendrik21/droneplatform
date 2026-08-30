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
  const customer_id = String(formData.get("customer_id") ?? "").trim() || null;
  const property_id = String(formData.get("property_id") ?? "").trim() || null;
  const planned_date = String(formData.get("planned_date") ?? "").trim() || null;
  const service_requested = String(formData.get("service_requested") ?? "").trim() || null;
  const notes = String(formData.get("notes") ?? "").trim() || null;

  const job = await backendFetch<Job>("/api/v1/jobs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ reference, customer_id, property_id, planned_date, service_requested, notes }),
  });

  revalidatePath("/jobs");
  redirect(`/jobs/${job.id}`);
}
