"use server";

import { revalidatePath } from "next/cache";
import { backendFetch, BackendError } from "@/lib/backend";

export type SettingsState = { error: string | null; saved: boolean };

export async function updateTimeZone(_previous: SettingsState, formData: FormData): Promise<SettingsState> {
  const timeZone = String(formData.get("time_zone") ?? "").trim();
  if (!timeZone) return { error: "Choose a time zone", saved: false };
  try {
    await backendFetch("/api/v1/organization", {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ time_zone: timeZone }),
    });
  } catch (error) {
    if (error instanceof BackendError && error.status === 403) {
      return { error: "Only an owner or administrator can change this setting", saved: false };
    }
    if (error instanceof BackendError && error.status === 422) {
      return { error: `Unknown time zone: ${timeZone}`, saved: false };
    }
    throw error;
  }
  revalidatePath("/settings");
  return { error: null, saved: true };
}
