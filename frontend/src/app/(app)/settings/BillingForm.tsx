"use client";

import { useActionState } from "react";
import type { Organization } from "@/lib/types";
import { type SettingsState, updateBillingDetails } from "./actions";

const initial: SettingsState = { error: null, saved: false };

const FIELDS: { name: keyof Organization; label: string; placeholder?: string; width?: string }[] = [
  { name: "legal_name", label: "Legal name", placeholder: "Loonbedrijf De Vlieger B.V." },
  { name: "address_line", label: "Address", placeholder: "Dijkweg 1" },
  { name: "postal_code", label: "Postal code", width: "w-32" },
  { name: "city", label: "City" },
  { name: "country_code", label: "Country (2 letters)", placeholder: "NL", width: "w-20" },
  { name: "kvk_number", label: "KvK number" },
  { name: "vat_number", label: "VAT number", placeholder: "NL123456789B01" },
  { name: "iban", label: "IBAN" },
];

// The sender on quotes and invoices. A sent quote or issued invoice keeps the
// details it was sent with; a change here applies to the next one.
export default function BillingForm({ organization }: { organization: Organization }) {
  const [state, action, pending] = useActionState(updateBillingDetails, initial);
  return (
    <form action={action} className="mt-3 grid max-w-xl grid-cols-[10rem_1fr] items-center gap-x-4 gap-y-2">
      {FIELDS.map((field) => (
        <label key={field.name} className="contents text-sm">
          <span className="text-muted">{field.label}</span>
          <input
            name={field.name}
            defaultValue={(organization[field.name] as string | null | undefined) ?? ""}
            placeholder={field.placeholder}
            className={`field ${field.width ?? "w-full"}`}
          />
        </label>
      ))}
      <label className="contents text-sm">
        <span className="text-muted">Payment term (days)</span>
        <input
          type="number"
          min={0}
          max={120}
          name="payment_term_days"
          defaultValue={organization.payment_term_days ?? 14}
          className="field w-20"
        />
      </label>
      <span />
      <div className="flex items-baseline gap-4">
        <button type="submit" className="btn" disabled={pending}>
          Save
        </button>
        {state.error && <p className="note-error">{state.error}</p>}
        {state.saved && !state.error && <p className="fine">Saved.</p>}
      </div>
    </form>
  );
}
