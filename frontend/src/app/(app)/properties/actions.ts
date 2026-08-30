"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { backendFetch } from "@/lib/backend";
import type { Property } from "@/lib/types";

export async function createProperty(formData: FormData) {
  const name = String(formData.get("name") ?? "").trim();
  if (!name) {
    throw new Error("Name is required");
  }

  const property = await backendFetch<Property>("/api/v1/properties", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  });

  revalidatePath("/properties");
  redirect(`/properties/${property.id}`);
}
