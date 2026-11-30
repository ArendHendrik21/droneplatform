import type { ApplicationRecord } from "@/lib/types";

// Application records (PROJECT_SPEC.md §13a; docs/adr/0005-application-record.md).
// Pure helpers shared by the Job page and its server actions, so the unit
// conversions and form handling are tested without a backend.

// Fallback zone for the regulation's local "date and start time"; the real
// zone comes from the record (record.time_zone) or, for a new record, the
// organization (GET /api/v1/organization). Matches DEFAULT_TIME_ZONE in
// backend/app/organizations/time_zone.py.
export const RECORD_TIME_ZONE = "Europe/Amsterdam";

// "Europe/Amsterdam" -> "Amsterdam", for labels.
export function zoneCity(timeZone: string): string {
  return (timeZone.split("/").pop() ?? timeZone).replace(/_/g, " ");
}

const M2_PER_HECTARE = 10_000;

// Field order and labels follow the Annex A items of Regulation (EU) 2023/564,
// then the fields PROJECT_SPEC.md §13a adds.
export const RECORD_FIELD_LABELS: Record<string, string> = {
  product_name: "Product name",
  authorisation_number: "Authorisation number",
  application_date: "Date",
  started_at: "Start time",
  dose_value: "Dose",
  dose_unit: "Dose unit",
  parcel_reference: "Parcel reference",
  area_treated_m2: "Area treated",
  crop_name: "Crop",
  crop_eppo_code: "EPPO code",
  growth_stage_bbch: "Growth stage (BBCH)",
  applicator_name: "Applicator",
  equipment: "Equipment",
  quantity_applied_value: "Quantity applied",
  quantity_applied_unit: "Quantity unit",
};

export function describeField(field: string): string {
  return RECORD_FIELD_LABELS[field] ?? field;
}

// --- unit conversions (FLIGHT_DATA_SPEC.md §9: explicit and tested) ---

export function squareMetresToHectares(m2: number): number {
  return m2 / M2_PER_HECTARE;
}

export function hectaresToSquareMetres(ha: number): number {
  // Rounded to the database column's 3 decimals so the value sent equals
  // the value stored.
  return Math.round(ha * M2_PER_HECTARE * 1000) / 1000;
}

export function formatHectares(m2: number | null): string | null {
  if (m2 === null) return null;
  return `${squareMetresToHectares(m2).toLocaleString("en-GB", { maximumFractionDigits: 4 })} ha`;
}

// --- time zone handling ---
//
// <input type="datetime-local"> yields a wall-clock time with no zone. The
// record means Amsterdam wall-clock time, regardless of where the server
// action runs, so the offset is resolved explicitly here.

function zoneOffsetMinutes(utcMillis: number, timeZone: string): number {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone,
    hourCycle: "h23",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  }).formatToParts(new Date(utcMillis));
  const get = (type: string) => Number(parts.find((p) => p.type === type)?.value);
  const asUtc = Date.UTC(get("year"), get("month") - 1, get("day"), get("hour"), get("minute"), get("second"));
  return Math.round((asUtc - utcMillis) / 60_000);
}

function pad(value: number): string {
  return String(value).padStart(2, "0");
}

/** "2026-06-01T08:30" (Amsterdam wall clock) -> "2026-06-01T08:30:00+02:00". */
export function localToIsoWithOffset(local: string, timeZone: string = RECORD_TIME_ZONE): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})$/.exec(local);
  if (!match) throw new Error(`Invalid local date-time: ${local}`);
  const [, y, mo, d, h, mi] = match.map(Number);
  const wallAsUtc = Date.UTC(y, mo - 1, d, h, mi);
  // Two passes settle the offset correctly around DST changes.
  let offset = zoneOffsetMinutes(wallAsUtc, timeZone);
  offset = zoneOffsetMinutes(wallAsUtc - offset * 60_000, timeZone);
  const sign = offset >= 0 ? "+" : "-";
  const abs = Math.abs(offset);
  return `${match[1]}-${match[2]}-${match[3]}T${match[4]}:${match[5]}:00${sign}${pad(Math.floor(abs / 60))}:${pad(abs % 60)}`;
}

/** ISO timestamp -> "YYYY-MM-DDTHH:mm" in the record time zone, for a datetime-local input. */
export function isoToLocalInput(iso: string | null, timeZone: string = RECORD_TIME_ZONE): string {
  if (!iso) return "";
  const millis = Date.parse(iso);
  const local = new Date(millis + zoneOffsetMinutes(millis, timeZone) * 60_000);
  return `${local.getUTCFullYear()}-${pad(local.getUTCMonth() + 1)}-${pad(local.getUTCDate())}T${pad(local.getUTCHours())}:${pad(local.getUTCMinutes())}`;
}

export function formatLocalStart(iso: string | null, timeZone: string = RECORD_TIME_ZONE): string | null {
  const local = isoToLocalInput(iso, timeZone);
  return local ? local.replace("T", " ") : null;
}

// --- form handling ---
//
// Every editable field is rendered as an input named `f_<field>` plus a
// hidden `orig_<field>` with the value the form was rendered with. Only
// fields whose text changed are sent, so opening and saving a record does
// not overwrite a value taken from flight data (and its provenance) with
// the same value re-typed by the operator. Area is shown in hectares and
// converted back to m² only when it actually changed.

export const FORM_FIELDS = [
  "product_name",
  "authorisation_number",
  "application_date",
  "started_at",
  "dose_value",
  "dose_unit",
  "parcel_reference",
  "area_treated_ha",
  "crop_name",
  "crop_eppo_code",
  "growth_stage_bbch",
  "applicator_name",
  "equipment",
  "quantity_applied_value",
  "quantity_applied_unit",
] as const;

type FormField = (typeof FORM_FIELDS)[number];

const NUMERIC_FIELDS = new Set<FormField>(["dose_value", "area_treated_ha", "quantity_applied_value"]);

/** The text each input starts with for an existing record (or "" for a new one). */
export function formInitialValues(
  record: ApplicationRecord | null,
  timeZone: string = record?.time_zone ?? RECORD_TIME_ZONE
): Record<FormField, string> {
  const text = (value: string | number | null | undefined) => (value === null || value === undefined ? "" : String(value));
  return {
    product_name: text(record?.product_name),
    authorisation_number: text(record?.authorisation_number),
    application_date: text(record?.application_date),
    started_at: isoToLocalInput(record?.started_at ?? null, timeZone),
    dose_value: text(record?.dose_value),
    dose_unit: text(record?.dose_unit),
    parcel_reference: text(record?.parcel_reference),
    area_treated_ha:
      record?.area_treated_m2 === null || record?.area_treated_m2 === undefined
        ? ""
        : String(squareMetresToHectares(record.area_treated_m2)),
    crop_name: text(record?.crop_name),
    crop_eppo_code: text(record?.crop_eppo_code),
    growth_stage_bbch: text(record?.growth_stage_bbch),
    applicator_name: text(record?.applicator_name),
    equipment: text(record?.equipment),
    quantity_applied_value: text(record?.quantity_applied_value),
    quantity_applied_unit: text(record?.quantity_applied_unit),
  };
}

function toApiValue(field: FormField, raw: string, timeZone: string): [string, unknown] {
  const value = raw.trim();
  if (value === "") {
    return [field === "area_treated_ha" ? "area_treated_m2" : field, null];
  }
  if (NUMERIC_FIELDS.has(field)) {
    const number = Number(value.replace(",", "."));
    if (!Number.isFinite(number)) {
      throw new Error(`${describeField(field === "area_treated_ha" ? "area_treated_m2" : field)} must be a number`);
    }
    if (field === "area_treated_ha") return ["area_treated_m2", hectaresToSquareMetres(number)];
    return [field, number];
  }
  if (field === "started_at") return [field, localToIsoWithOffset(value, timeZone)];
  return [field, value];
}

/** Request body for PATCH (only changed fields) or POST (only filled fields).
 * The form carries the zone its start time is in as a hidden `time_zone`. */
export function recordPayloadFromForm(formData: FormData, { onlyChanged }: { onlyChanged: boolean }) {
  const timeZone = String(formData.get("time_zone") ?? "") || RECORD_TIME_ZONE;
  const payload: Record<string, unknown> = {};
  for (const field of FORM_FIELDS) {
    const raw = String(formData.get(`f_${field}`) ?? "");
    if (onlyChanged) {
      const original = String(formData.get(`orig_${field}`) ?? "");
      if (raw.trim() === original.trim()) continue;
    } else if (raw.trim() === "") {
      continue;
    }
    const [key, value] = toApiValue(field, raw, timeZone);
    payload[key] = value;
  }
  return payload;
}

// --- presentation of provenance ---

export function describeOrigin(record: ApplicationRecord, field: string): string | null {
  const row = record.provenance[field];
  if (!row) return null;
  // A drone measures liquid only: a quantity taken from flights is spray
  // liquid (product plus water), not product (ADR 0005, correction).
  if (field.startsWith("quantity_applied") && row.derivation_type !== "user_entered") {
    return row.source_format === "flights" ? "From flights - spray liquid" : "From flight - spray liquid";
  }
  if (row.source_format === "property") return "From the property";
  if (row.derivation_type === "user_entered") return "Entered";
  if (row.source_format === "parcel_coverage") return "From flights, within the parcel (calculated)";
  if (row.source_format === "flights") return "From flights (combined)";
  if (row.derivation_type === "calculated") return "From flight (calculated)";
  return "From flight";
}
