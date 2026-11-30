import type { DocumentKind, StoredDocument } from "./types";

export const DOCUMENT_KIND_LABEL: Record<DocumentKind, string> = {
  authorization: "Authorization or permit",
  operator_registration: "Operator registration",
  certificate: "Certificate",
  insurance: "Insurance",
  notification: "Notification (e.g. SCIA)",
  subsidy: "Subsidy decision",
  product_label: "Product label",
  customer_provided: "From the customer",
  other: "Other",
};

// Which kinds make sense where: permits and the like belong to the
// organization; a job or customer mostly gets the rest.
export const ORGANIZATION_KINDS: DocumentKind[] = [
  "authorization",
  "operator_registration",
  "certificate",
  "insurance",
  "subsidy",
  "other",
];
export const JOB_KINDS: DocumentKind[] = [
  "notification",
  "product_label",
  "customer_provided",
  "authorization",
  "other",
];
export const CUSTOMER_KINDS: DocumentKind[] = ["customer_provided", "authorization", "other"];

export type Validity = "expired" | "expiring" | "not_yet" | null;

// today: "YYYY-MM-DD" (calendar day, no time zone shift).
export function validity(document: Pick<StoredDocument, "valid_from" | "valid_until">, today: string): Validity {
  if (document.valid_until && document.valid_until < today) return "expired";
  if (document.valid_from && document.valid_from > today) return "not_yet";
  if (document.valid_until) {
    const until = Date.parse(`${document.valid_until}T00:00:00Z`);
    const now = Date.parse(`${today}T00:00:00Z`);
    if (until - now <= 30 * 24 * 3600 * 1000) return "expiring";
  }
  return null;
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1).replace(".", ",")} MB`;
}
