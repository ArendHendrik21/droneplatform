"use server";

import { revalidatePath } from "next/cache";
import { backendFetch, BackendError } from "@/lib/backend";
import type { CalendarFeedCreated } from "@/lib/types";

export type CalendarFormState = { error: string | null; url: string | null };

// The backend returns the link once (only its hash is stored), so it is
// handed straight back to the form (docs/adr/0017-expiry-calendar.md).
export async function createCalendarFeed(): Promise<CalendarFormState> {
  try {
    const created = await backendFetch<CalendarFeedCreated>("/api/v1/calendar-feed", { method: "POST" });
    revalidatePath("/settings");
    return { error: null, url: created.url };
  } catch (error) {
    return {
      error: error instanceof BackendError ? `Request failed (${error.status})` : "Something went wrong",
      url: null,
    };
  }
}

export async function revokeCalendarFeed(): Promise<void> {
  await backendFetch("/api/v1/calendar-feed/revoke", { method: "POST" });
  revalidatePath("/settings");
}
