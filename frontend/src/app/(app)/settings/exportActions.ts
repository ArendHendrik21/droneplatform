"use server";

import { revalidatePath } from "next/cache";
import { backendFetch, BackendError } from "@/lib/backend";

export type ExportFormState = { error: string | null };

export async function requestOrganizationExport(): Promise<ExportFormState> {
  try {
    await backendFetch("/api/v1/organization/exports", { method: "POST" });
    revalidatePath("/settings");
    return { error: null };
  } catch (error) {
    if (error instanceof BackendError && error.status === 409) {
      return { error: "An export is already being prepared." };
    }
    return { error: error instanceof BackendError ? `Request failed (${error.status})` : "Something went wrong" };
  }
}
