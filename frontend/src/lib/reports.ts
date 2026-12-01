import type { ReportLanguage, ReportRecordRow, ReportSection, ReportSnapshot } from "@/lib/types";

// Customer reports (docs/adr/0007-customer-report.md). The report is in its
// own language (docs/adr/0020-report-languages.md): the preview takes the
// fixed texts from the backend's catalog, keyed by the Dutch text, and
// formats numbers and dates the way the PDF does. The operator's controls
// stay in the app's language.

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
  language: ReportLanguage | null;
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
  const language = String(formData.get("language") ?? "").trim();
  return {
    excluded_sections: excluded,
    operator_note: note || null,
    language: (language || null) as ReportLanguage | null,
  };
}

export type ReportTexts = Record<string, string>;

// t("Opdracht {reference}", { reference }) in the report's language; Dutch
// when texts is empty (the Dutch text is the key).
export function translator(texts: ReportTexts) {
  return (dutch: string, values: Record<string, string | number> = {}) =>
    (texts[dutch] ?? dutch).replace(/\{(\w+)\}/g, (match, name) =>
      name in values ? String(values[name]) : match
    );
}

function decimal(value: number, places: number, lang: ReportLanguage = "nl"): string {
  const [whole, fraction] = value.toFixed(places).split(".");
  const negative = whole.startsWith("-");
  const digits = negative ? whole.slice(1) : whole;
  const [thousands, point] = lang === "en" ? [",", "."] : [".", ","];
  const grouped = digits.replace(/\B(?=(\d{3})+(?!\d))/g, thousands);
  return `${negative ? "-" : ""}${grouped}${fraction ? `${point}${fraction}` : ""}`;
}

export function formatHaNl(m2: number | null | undefined, lang: ReportLanguage = "nl"): string | null {
  return m2 === null || m2 === undefined ? null : `${decimal(m2 / 10_000, 2, lang)} ha`;
}

export function formatPercentNl(value: number | null | undefined, lang: ReportLanguage = "nl"): string | null {
  return value === null || value === undefined ? null : `${decimal(value, 1, lang)}%`;
}

export function formatLitresNl(value: number | null | undefined, lang: ReportLanguage = "nl"): string | null {
  return value === null || value === undefined ? null : `${decimal(value, 1, lang)} L`;
}

export function formatDurationNl(
  seconds: number | null | undefined,
  t: (dutch: string, values?: Record<string, string | number>) => string = translator({})
): string | null {
  if (seconds === null || seconds === undefined) return null;
  const total = Math.round(seconds);
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const secs = total % 60;
  if (hours) return t("{hours} u {minutes} min", { hours, minutes: String(minutes).padStart(2, "0") });
  if (minutes) return t("{minutes} min {seconds} s", { minutes, seconds: String(secs).padStart(2, "0") });
  return `${secs} s`;
}

export function formatDateNl(iso: string | null | undefined, lang: ReportLanguage = "nl"): string | null {
  if (!iso) return null;
  const [year, month, day] = iso.slice(0, 10).split("-");
  const separator = lang === "nl" ? "-" : lang === "de" ? "." : "/";
  return [day, month, year].join(separator);
}

function formatValue(value: string | number | null, lang: ReportLanguage = "nl"): string | null {
  if (value === null || value === undefined || value === "") return null;
  if (typeof value === "number") return decimal(value, 3, lang).replace(/[.,]?0+$/, "");
  return value;
}

export function flightDates(snapshot: ReportSnapshot, texts: ReportTexts = {}): string | null {
  const t = translator(texts);
  const lang = snapshot.language ?? "nl";
  const first = formatDateNl(snapshot.job.first_flight_date, lang);
  const last = formatDateNl(snapshot.job.last_flight_date, lang);
  if (!first || !last) return null;
  const range = first === last ? first : t("{first} t/m {last}", { first, last });
  return snapshot.job.flight_dates_from_file_name ? `${range}${t(" (volgens bestandsnaam van de drone)")}` : range;
}

const TYPE_OF_USE: Record<string, string> = {
  surface_area: "Behandeling van oppervlakten (bijlage, deel A)",
};

export interface RecordDisplayRow {
  label: string;
  value: string | null;
  origin: string | null;
}

// The same rows, in the same order, as the PDF (app/reports/pdf.py), in the
// report's language.
export function recordDisplayRows(
  record: {
    rows: ReportRecordRow[];
    start_time_local: string | null;
    time_zone: string;
  },
  texts: ReportTexts = {},
  lang: ReportLanguage = "nl"
): RecordDisplayRow[] {
  const t = translator(texts);
  const cells = new Map(record.rows.map((row) => [row.field, row]));
  const value = (name: string) => cells.get(name)?.value ?? null;
  const origin = (name: string) => cells.get(name)?.origin_label ?? null;
  const joined = (valueName: string, unitName: string) => {
    const number = formatValue(value(valueName), lang);
    const unit = value(unitName);
    if (number === null) return null;
    return unit ? `${number} ${unit}` : number;
  };
  const area = value("area_treated_ha");
  const typeOfUse = value("type_of_use");
  const rows: RecordDisplayRow[] = [
    {
      label: "Soort gebruik",
      value: typeof typeOfUse === "string" ? (TYPE_OF_USE[typeOfUse] ? t(TYPE_OF_USE[typeOfUse]) : typeOfUse) : null,
      origin: null,
    },
    { label: "Middel", value: formatValue(value("product_name"), lang), origin: origin("product_name") },
    {
      label: "Toelatingsnummer",
      value: formatValue(value("authorisation_number"), lang),
      origin: origin("authorisation_number"),
    },
    {
      label: "Datum",
      value: formatDateNl(value("application_date") as string | null, lang),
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
      value: formatValue(value("parcel_reference"), lang),
      origin: origin("parcel_reference"),
    },
    {
      label: "Behandelde oppervlakte",
      value: typeof area === "number" ? `${decimal(area, 2, lang)} ha` : null,
      origin: origin("area_treated_ha"),
    },
    { label: "Gewas", value: formatValue(value("crop_name"), lang), origin: origin("crop_name") },
    { label: "EPPO-code gewas", value: formatValue(value("crop_eppo_code"), lang), origin: origin("crop_eppo_code") },
    {
      label: "Groeistadium (BBCH)",
      value: formatValue(value("growth_stage_bbch"), lang),
      origin: origin("growth_stage_bbch"),
    },
    { label: "Apparatuur", value: formatValue(value("equipment"), lang), origin: origin("equipment") },
    {
      label: "Toegepaste hoeveelheid",
      value: joined("quantity_applied_value", "quantity_applied_unit"),
      origin: origin("quantity_applied_value"),
    },
  ];
  return rows.map((row) => ({ ...row, label: t(row.label) }));
}

export const REPORT_STATUS_LABEL: Record<string, string> = {
  generating: "Generating…",
  ready: "Ready",
  failed: "Failed",
};
