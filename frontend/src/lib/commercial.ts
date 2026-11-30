import type { LineItem, LineUnit } from "@/lib/types";

// Quotes and invoices (docs/adr/0010-quotes-invoices.md). The backend is the
// source of truth for totals; the editor shows a live preview with the same
// rules: each line rounded to the cent (half up), VAT per rate.

export const UNITS: { value: LineUnit; label: string }[] = [
  { value: "area", label: "ha" },
  { value: "volume", label: "L" },
  { value: "mass", label: "kg" },
  { value: "hour", label: "hour" },
  { value: "piece", label: "piece" },
  { value: "km", label: "km" },
];

export const VAT_RATES = ["21", "9", "0"];

export function formatEuro(cents: number): string {
  const sign = cents < 0 ? "-" : "";
  const abs = Math.abs(cents);
  const whole = Math.floor(abs / 100)
    .toString()
    .replace(/\B(?=(\d{3})+(?!\d))/g, ".");
  return `${sign}€ ${whole},${String(abs % 100).padStart(2, "0")}`;
}

// "45,00" / "45.5" / "€ 1.234,50" -> cents; null when not a price.
export function parseEuro(input: string): number | null {
  const cleaned = input.replace(/[€\s]/g, "");
  if (!cleaned) return null;
  let normalized = cleaned;
  if (cleaned.includes(",")) normalized = cleaned.replace(/\./g, "").replace(",", ".");
  if (!/^\d+(\.\d{1,2})?$/.test(normalized)) return null;
  return Math.round(Number(normalized) * 100);
}

// What the operator types: hectares for area, the unit itself otherwise.
export function displayQuantity(line: LineItem): string {
  const value = Number(line.quantity);
  if (line.unit === "area") return trim(value / 10_000, 4);
  return trim(value, 3);
}

export function storedQuantity(unit: LineUnit, typed: string): string | null {
  const value = Number(typed.replace(",", "."));
  if (!typed.trim() || !Number.isFinite(value) || value < 0) return null;
  return unit === "area" ? trim(value * 10_000, 3) : trim(value, 3);
}

function trim(value: number, places: number): string {
  return value.toFixed(places).replace(/\.?0+$/, "") || "0";
}

export function lineTotalCents(line: LineItem): number {
  const priced = line.unit === "area" ? Number(line.quantity) / 10_000 : Number(line.quantity);
  return roundHalfUp(priced * line.unit_price_cents);
}

function roundHalfUp(value: number): number {
  // Guard against binary noise (69169.04999...) before rounding.
  return Math.floor(Number(value.toFixed(6)) + 0.5);
}

export function previewTotals(lines: LineItem[]): { subtotal: number; vat: number; total: number } {
  const byRate = new Map<string, number>();
  for (const line of lines) byRate.set(line.vat_rate, (byRate.get(line.vat_rate) ?? 0) + lineTotalCents(line));
  let subtotal = 0;
  let vat = 0;
  for (const [rate, base] of byRate) {
    subtotal += base;
    vat += roundHalfUp((base * Number(rate)) / 100);
  }
  return { subtotal, vat, total: subtotal + vat };
}

export function formatAreaHa(m2: number | null | undefined): string {
  if (m2 === null || m2 === undefined) return "—";
  return `${(m2 / 10_000).toFixed(2)} ha`;
}

export const STATUS_LABEL: Record<string, string> = {
  draft: "Draft",
  sent: "Sent",
  accepted: "Accepted",
  declined: "Declined",
  cancelled: "Cancelled",
  issued: "Issued",
  paid: "Paid",
};

export const AREA_BASIS_LABEL: Record<string, string> = {
  quoted: "area as quoted",
  executed: "executed area",
  manual: "area entered by hand",
};

export const BILLING_FIELD_LABEL: Record<string, string> = {
  legal_name: "legal name",
  address_line: "address",
  postal_code: "postal code",
  city: "city",
  kvk_number: "KvK number",
  vat_number: "VAT number",
  iban: "IBAN",
};
