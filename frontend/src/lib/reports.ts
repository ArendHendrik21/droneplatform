import type { ReportRecordRow, ReportSection, ReportSnapshot } from "@/lib/types";

// Customer reports (docs/adr/0007-customer-report.md). The report itself is
// Dutch - it is written for the grower - so the preview formats numbers the
// way the PDF does (decimal comma, hectares). The operator's controls stay
// in the app's language.

export const REPORT_SECTIONS: { key: ReportSection; label: string; title: string }[] = [
  { key: "coverage", label: "Coverage and map", title: "Dekking" },
  { key: "observations", label: "Observations (signed only)", title: "Waarnemingen" },
  { key: "field", label: "Parcel", title: "Perceel" },
  { key: "flights", label: "Flights", title: "Vluchten" },
  { key: "application", label: "Treatment record", title: "Registratie gewasbescherming" },
  { key: "data_quality", label: "Data quality and limitations", title: "Datakwaliteit en beperkingen" },
];

export const UNAVAILABLE = "niet beschikbaar";
export const NOT_FILLED = "niet ingevuld";

export interface ReportRequestPayload {
  excluded_sections: { section: ReportSection; reason: string | null }[];
  operator_note: string | null;
}

// The form has an "include_<section>" checkbox per section (checked = in the
// report) and an optional "reason_<section>" for a section left out.
export function reportPayloadFromForm(formData: FormData): ReportRequestPayload {
  const excluded = REPORT_SECTIONS.filter(({ key }) => formData.get(`include_${key}`) !== "on").map(
    ({ key }) => {
      const reason = String(formData.get(`reason_${key}`) ?? "").trim();
      return { section: key, reason: reason || null };
    }
  );
  const note = String(formData.get("operator_note") ?? "").trim();
  return { excluded_sections: excluded, operator_note: note || null };
}

function decimal(value: number, places: number): string {
  const [whole, fraction] = value.toFixed(places).split(".");
  const negative = whole.startsWith("-");
  const digits = negative ? whole.slice(1) : whole;
  const grouped = digits.replace(/\B(?=(\d{3})+(?!\d))/g, ".");
  return `${negative ? "-" : ""}${grouped}${fraction ? `,${fraction}` : ""}`;
}

export function formatHaNl(m2: number | null | undefined): string | null {
  return m2 === null || m2 === undefined ? null : `${decimal(m2 / 10_000, 2)} ha`;
}

export function formatPercentNl(value: number | null | undefined): string | null {
  return value === null || value === undefined ? null : `${decimal(value, 1)}%`;
}

export function formatLitresNl(value: number | null | undefined): string | null {
  return value === null || value === undefined ? null : `${decimal(value, 1)} L`;
}

export function formatDurationNl(seconds: number | null | undefined): string | null {
  if (seconds === null || seconds === undefined) return null;
  const total = Math.round(seconds);
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const secs = total % 60;
  if (hours) return `${hours} u ${String(minutes).padStart(2, "0")} min`;
  if (minutes) return `${minutes} min ${String(secs).padStart(2, "0")} s`;
  return `${secs} s`;
}

export function formatDateNl(iso: string | null | undefined): string | null {
  if (!iso) return null;
  const [year, month, day] = iso.slice(0, 10).split("-");
  return `${day}-${month}-${year}`;
}

function formatValue(value: string | number | null): string | null {
  if (value === null || value === undefined || value === "") return null;
  if (typeof value === "number") return decimal(value, 3).replace(/,?0+$/, "");
  return value;
}

// A sum over some flights says over how many, as in the PDF.
export function knownOf(text: string | null, known: number, total: number): string | null {
  if (text === null || known === total) return text;
  return `${text} (${known} van ${total})`;
}

// The per-aircraft table appears when more than one drone flew the job, or
// when some flights could not be assigned to the one that did (ADR 0018).
export function showReportAircraft(section: ReportSnapshot["sections"]["flights"]): boolean {
  const aircraft = section.aircraft ?? [];
  const unidentified = section.unidentified_aircraft_flight_count ?? 0;
  return aircraft.length > 1 || (aircraft.length > 0 && unidentified > 0);
}

export function flightDates(snapshot: ReportSnapshot): string | null {
  const first = formatDateNl(snapshot.job.first_flight_date);
  const last = formatDateNl(snapshot.job.last_flight_date);
  if (!first || !last) return null;
  const range = first === last ? first : `${first} t/m ${last}`;
  return snapshot.job.flight_dates_from_file_name ? `${range} (volgens bestandsnaam van de drone)` : range;
}

const TYPE_OF_USE: Record<string, string> = {
  surface_area: "Behandeling van oppervlakten (bijlage, deel A)",
};

export interface RecordDisplayRow {
  label: string;
  value: string | null;
  origin: string | null;
}

// The same rows, in the same order, as the PDF (app/reports/pdf.py).
export function recordDisplayRows(record: {
  rows: ReportRecordRow[];
  start_time_local: string | null;
  time_zone: string;
}): RecordDisplayRow[] {
  const cells = new Map(record.rows.map((row) => [row.field, row]));
  const value = (name: string) => cells.get(name)?.value ?? null;
  const origin = (name: string) => cells.get(name)?.origin_label ?? null;
  const joined = (valueName: string, unitName: string) => {
    const number = formatValue(value(valueName));
    const unit = value(unitName);
    if (number === null) return null;
    return unit ? `${number} ${unit}` : number;
  };
  const area = value("area_treated_ha");
  const typeOfUse = value("type_of_use");
  return [
    {
      label: "Soort gebruik",
      value: typeof typeOfUse === "string" ? (TYPE_OF_USE[typeOfUse] ?? typeOfUse) : null,
      origin: null,
    },
    { label: "Middel", value: formatValue(value("product_name")), origin: origin("product_name") },
    {
      label: "Toelatingsnummer",
      value: formatValue(value("authorisation_number")),
      origin: origin("authorisation_number"),
    },
    {
      label: "Datum",
      value: formatDateNl(value("application_date") as string | null),
      origin: origin("application_date"),
    },
    {
      label: "Starttijd",
      value: record.start_time_local ? `${record.start_time_local} (${record.time_zone})` : null,
      origin: origin("started_at"),
    },
    { label: "Dosering", value: joined("dose_value", "dose_unit"), origin: origin("dose_value") },
    {
      label: "Perceelreferentie",
      value: formatValue(value("parcel_reference")),
      origin: origin("parcel_reference"),
    },
    {
      label: "Behandelde oppervlakte",
      value: typeof area === "number" ? `${decimal(area, 2)} ha` : null,
      origin: origin("area_treated_ha"),
    },
    { label: "Gewas", value: formatValue(value("crop_name")), origin: origin("crop_name") },
    { label: "EPPO-code gewas", value: formatValue(value("crop_eppo_code")), origin: origin("crop_eppo_code") },
    {
      label: "Groeistadium (BBCH)",
      value: formatValue(value("growth_stage_bbch")),
      origin: origin("growth_stage_bbch"),
    },
    { label: "Apparatuur", value: formatValue(value("equipment")), origin: origin("equipment") },
    {
      label: "Toegepaste hoeveelheid",
      value: joined("quantity_applied_value", "quantity_applied_unit"),
      origin: origin("quantity_applied_value"),
    },
  ];
}

export const REPORT_STATUS_LABEL: Record<string, string> = {
  generating: "Generating…",
  ready: "Ready",
  failed: "Failed",
};
