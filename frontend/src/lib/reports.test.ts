import { describe, expect, it } from "vitest";
import {
  flightDates,
  knownOf,
  showReportAircraft,
  formatDateNl,
  formatDurationNl,
  formatHaNl,
  formatLitresNl,
  formatPercentNl,
  recordDisplayRows,
  reportPayloadFromForm,
} from "./reports";
import type { ReportSnapshot } from "./types";

describe("reportPayloadFromForm", () => {
  it("excludes every unchecked section with its optional reason, and trims the note", () => {
    const fd = new FormData();
    fd.set("include_observations", "on");
    fd.set("include_flights", "on");
    fd.set("include_field", "on");
    fd.set("include_application", "on");
    fd.set("reason_coverage", "  Klant wil alleen de registratie ");
    fd.set("operator_note", "  Slootkant overgeslagen.  ");
    expect(reportPayloadFromForm(fd)).toEqual({
      excluded_sections: [
        { section: "coverage", reason: "Klant wil alleen de registratie" },
        { section: "data_quality", reason: null },
      ],
      operator_note: "Slootkant overgeslagen.",
    });
  });

  it("sends no note when it is blank", () => {
    const fd = new FormData();
    fd.set("operator_note", "   ");
    expect(reportPayloadFromForm(fd).operator_note).toBeNull();
  });
});

describe("Dutch formatting (same as the PDF)", () => {
  it("formats with a decimal comma and keeps missing values missing", () => {
    expect(formatHaNl(125_000)).toBe("12,50 ha");
    expect(formatHaNl(12_345_678)).toBe("1.234,57 ha");
    expect(formatHaNl(0)).toBe("0,00 ha");
    expect(formatHaNl(null)).toBeNull();
    expect(formatPercentNl(80)).toBe("80,0%");
    expect(formatLitresNl(120.5)).toBe("120,5 L");
    expect(formatLitresNl(undefined)).toBeNull();
    expect(formatDurationNl(59)).toBe("59 s");
    expect(formatDurationNl(1140)).toBe("19 min 00 s");
    expect(formatDurationNl(3900)).toBe("1 u 05 min");
    expect(formatDurationNl(null)).toBeNull();
    expect(formatDateNl("2026-05-12")).toBe("12-05-2026");
    expect(formatDateNl(null)).toBeNull();
  });

  it("marks flight dates that come from the drone's file name", () => {
    const job = {
      reference: "x",
      customer_name: null,
      property_name: null,
      service_requested: null,
      planned_date: null,
      first_flight_date: "2026-05-12",
      last_flight_date: "2026-05-13",
      flight_dates_from_file_name: true,
    };
    expect(flightDates({ job } as ReportSnapshot)).toBe("12-05-2026 t/m 13-05-2026 (volgens bestandsnaam van de drone)");
    expect(flightDates({ job: { ...job, last_flight_date: "2026-05-12", flight_dates_from_file_name: false } } as ReportSnapshot)).toBe(
      "12-05-2026"
    );
    expect(flightDates({ job: { ...job, first_flight_date: null } } as ReportSnapshot)).toBeNull();
  });
});

describe("recordDisplayRows", () => {
  it("joins values with their units and keeps the origin of each value", () => {
    const rows = recordDisplayRows({
      start_time_local: "08:30",
      time_zone: "Europe/Amsterdam",
      rows: [
        { field: "type_of_use", label: "", value: "surface_area", origin: null, origin_label: null },
        { field: "product_name", label: "", value: "Middel X", origin: "entered_by_operator", origin_label: "Ingevoerd door uitvoerder" },
        { field: "dose_value", label: "", value: 1.5, origin: "entered_by_operator", origin_label: "Ingevoerd door uitvoerder" },
        { field: "dose_unit", label: "", value: "L/ha", origin: null, origin_label: null },
        { field: "area_treated_ha", label: "", value: 8.96, origin: "calculated_from_flight_data", origin_label: "Berekend uit vluchtgegevens" },
        { field: "authorisation_number", label: "", value: null, origin: null, origin_label: null },
      ],
    });
    const byLabel = Object.fromEntries(rows.map((r) => [r.label, r]));
    expect(byLabel["Soort gebruik"].value).toBe("Behandeling van oppervlakten (bijlage, deel A)");
    expect(byLabel["Dosering"]).toEqual({ label: "Dosering", value: "1,5 L/ha", origin: "Ingevoerd door uitvoerder" });
    expect(byLabel["Behandelde oppervlakte"].value).toBe("8,96 ha");
    expect(byLabel["Behandelde oppervlakte"].origin).toBe("Berekend uit vluchtgegevens");
    expect(byLabel["Starttijd"].value).toBe("08:30 (Europe/Amsterdam)");
    expect(byLabel["Toelatingsnummer"].value).toBeNull();
    expect(byLabel["Gewas"].value).toBeNull();
  });
});

describe("per-aircraft figures (ADR 0018)", () => {
  const row = {
    label: "T50-01",
    make_model: "DJI Agras T50",
    identifier: "SN-A",
    flight_count: 2,
    application_flight_count: 2,
    duration_seconds: 600,
    duration_known_count: 2,
    application_volume_liters: 40,
    volume_known_count: 2,
  };

  it("says over how many flights a partial sum runs, and keeps missing missing", () => {
    expect(knownOf("10 min", 2, 2)).toBe("10 min");
    expect(knownOf("10 min", 1, 2)).toBe("10 min (1 van 2)");
    expect(knownOf(null, 0, 2)).toBeNull();
  });

  it("shows the table only when it adds something", () => {
    expect(showReportAircraft({ included: true })).toBe(false); // snapshot before schema 4
    expect(showReportAircraft({ included: true, aircraft: [row] })).toBe(false);
    expect(showReportAircraft({ included: true, aircraft: [row, { ...row, identifier: "SN-B" }] })).toBe(true);
    expect(
      showReportAircraft({ included: true, aircraft: [row], unidentified_aircraft_flight_count: 1 })
    ).toBe(true);
  });
});
