"use server";

import { revalidatePath } from "next/cache";
import { backendFetch } from "@/lib/backend";

export async function updateCustomer(customerId: string, formData: FormData) {
  const name = String(formData.get("name") ?? "").trim();
  if (!name) {
    throw new Error("Name is required");
  }
  const contact_email = String(formData.get("contact_email") ?? "").trim() || null;
  const contact_phone = String(formData.get("contact_phone") ?? "").trim() || null;
  // The addressee on quotes and invoices.
  const billing = Object.fromEntries(
    ["billing_address_line", "billing_postal_code", "billing_city", "billing_country_code", "vat_number"].map(
      (field) => [field, String(formData.get(field) ?? "").trim() || null]
    )
  );

  // Language new customer reports start in (docs/adr/0020-report-languages.md).
  const report_language = String(formData.get("report_language") ?? "").trim() || null;

  await backendFetch(`/api/v1/customers/${customerId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, contact_email, contact_phone, ...billing, report_language }),
  });

  revalidatePath(`/customers/${customerId}`);
  revalidatePath("/customers");
}
