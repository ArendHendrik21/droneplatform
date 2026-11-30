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

const BILLING_FIELDS = [
  "legal_name",
  "address_line",
  "postal_code",
  "city",
  "country_code",
  "kvk_number",
  "vat_number",
  "iban",
] as const;

export async function updateBillingDetails(_previous: SettingsState, formData: FormData): Promise<SettingsState> {
  const payload: Record<string, string | number | null> = {};
  for (const field of BILLING_FIELDS) {
    const value = String(formData.get(field) ?? "").trim();
    payload[field] = value || null;
  }
  const term = Number(formData.get("payment_term_days"));
  if (Number.isInteger(term) && term >= 0) payload.payment_term_days = term;
  try {
    await backendFetch("/api/v1/organization", {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  } catch (error) {
    if (error instanceof BackendError && error.status === 403) {
      return { error: "Only an owner or administrator can change this setting", saved: false };
    }
    if (error instanceof BackendError && error.status === 422) {
      return { error: "Check the fields: one of them is too long or not valid", saved: false };
    }
    throw error;
  }
  revalidatePath("/settings");
  return { error: null, saved: true };
}

export async function updateUasRegistration(_previous: SettingsState, formData: FormData): Promise<SettingsState> {
  const country = String(formData.get("uas_registration_country") ?? "").trim().toUpperCase();
  if (!/^[A-Z]{2}$/.test(country)) return { error: "Enter a two-letter country code, e.g. IT or AT", saved: false };
  try {
    await backendFetch("/api/v1/organization", {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ uas_registration_country: country }),
    });
  } catch (error) {
    if (error instanceof BackendError && error.status === 403) {
      return { error: "Only an owner or administrator can change this setting", saved: false };
    }
    throw error;
  }
  revalidatePath("/settings");
  return { error: null, saved: true };
}
