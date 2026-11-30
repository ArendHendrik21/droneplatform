import { describe, expect, it } from "vitest";
import {
  describeOrigin,
  formInitialValues,
  formatHectares,
  hectaresToSquareMetres,
  isoToLocalInput,
  localToIsoWithOffset,
  recordPayloadFromForm,
  squareMetresToHectares,
  formatLocalStart,
  zoneCity,
} from "./applicationRecords";
import type { ApplicationRecord } from "./types";

function record(overrides: Partial<ApplicationRecord> = {}): ApplicationRecord {
  return {
    id: "rec-1",
    job_id: "job-1",
    type_of_use: "surface_area",
    product_name: "Example Fungicide",
    authorisation_number: null,
    application_date: "2026-06-01",
    started_at: "2026-06-01T06:30:00Z",
    time_zone: "Europe/Amsterdam",
    dose_value: 1.5,
    dose_unit: "L/ha",
    parcel_reference: null,
    area_treated_m2: 6059.293,
    crop_name: null,
    crop_eppo_code: null,
    growth_stage_bbch: null,
    applicator_name: null,
    equipment: "DJI Agras T40",
    quantity_applied_value: null,
    quantity_applied_unit: null,
    created_by_user_id: null,
    created_at: "2026-06-01T10:00:00Z",
    updated_at: "2026-06-01T10:00:00Z",
    voided_at: null,
    void_reason: null,
    missing_fields: [],
    check_label_fields: [],
    provenance: {},
    prefill_notes: [],
    ...overrides,
  };
}

function formFrom(fields: Record<string, string>): FormData {
  const fd = new FormData();
  for (const [key, value] of Object.entries(fields)) fd.set(key, value);
  return fd;
}

describe("area conversion", () => {
  it("converts between m² and hectares explicitly", () => {
    expect(squareMetresToHectares(25_000)).toBe(2.5);
    expect(hectaresToSquareMetres(2.5)).toBe(25_000);
    expect(hectaresToSquareMetres(0.6059293)).toBe(6059.293);
  });

  it("formats missing area as null, never as 0 ha", () => {
    expect(formatHectares(null)).toBeNull();
    expect(formatHectares(25_000)).toBe("2.5 ha");
  });
});

describe("Amsterdam wall-clock time", () => {
  it("adds the summer offset", () => {
    expect(localToIsoWithOffset("2026-06-01T08:30")).toBe("2026-06-01T08:30:00+02:00");
  });

  it("adds the winter offset", () => {
    expect(localToIsoWithOffset("2026-12-01T08:30")).toBe("2026-12-01T08:30:00+01:00");
  });

  it("shows a UTC timestamp as Amsterdam local time", () => {
    expect(isoToLocalInput("2026-06-01T06:30:00Z")).toBe("2026-06-01T08:30");
    expect(isoToLocalInput("2026-06-01T23:30:00Z")).toBe("2026-06-02T01:30");
    expect(isoToLocalInput(null)).toBe("");
  });

  it("round-trips", () => {
    const iso = localToIsoWithOffset("2026-03-29T10:15");
    expect(isoToLocalInput(iso)).toBe("2026-03-29T10:15");
  });

  it("rejects malformed input", () => {
    expect(() => localToIsoWithOffset("01-06-2026 08:30")).toThrow();
  });
});

describe("time zones", () => {
  it("converts the start time in the form's zone, not always Amsterdam", () => {
    const payload = recordPayloadFromForm(
      formFrom({ f_started_at: "2026-06-01T08:30", time_zone: "Europe/Athens" }),
      { onlyChanged: false }
    );
    expect(payload).toEqual({ started_at: "2026-06-01T08:30:00+03:00" });
  });

  it("shows a stored start in the record's zone", () => {
    expect(formatLocalStart("2026-06-01T06:30:00Z", "Europe/Lisbon")).toBe("2026-06-01 07:30");
    expect(formatLocalStart("2026-06-01T06:30:00Z")).toBe("2026-06-01 08:30");
  });

  it("labels a zone by its city", () => {
    expect(zoneCity("Europe/Amsterdam")).toBe("Amsterdam");
    expect(zoneCity("America/Los_Angeles")).toBe("Los Angeles");
  });
});

describe("recordPayloadFromForm", () => {
  it("sends only filled fields for a new record, converting hectares and local time", () => {
    const payload = recordPayloadFromForm(
      formFrom({
        f_product_name: " Example Fungicide ",
        f_area_treated_ha: "2,5",
        f_started_at: "2026-06-01T08:30",
        f_dose_value: "1.5",
        f_crop_name: "",
      }),
      { onlyChanged: false }
    );
    expect(payload).toEqual({
      product_name: "Example Fungicide",
      area_treated_m2: 25_000,
      started_at: "2026-06-01T08:30:00+02:00",
      dose_value: 1.5,
    });
  });

  it("sends only changed fields when editing, so flight-derived values are not re-entered", () => {
    const initial = formInitialValues(record());
    const fields: Record<string, string> = {};
    for (const [key, value] of Object.entries(initial)) {
      fields[`f_${key}`] = value;
      fields[`orig_${key}`] = value;
    }
    fields.f_parcel_reference = "NL-0001";
    fields.f_dose_value = "";

    expect(recordPayloadFromForm(formFrom(fields), { onlyChanged: true })).toEqual({
      parcel_reference: "NL-0001",
      dose_value: null,
    });
  });

  it("rejects text in a number field", () => {
    expect(() => recordPayloadFromForm(formFrom({ f_dose_value: "a lot" }), { onlyChanged: false })).toThrow(
      /dose must be a number/i
    );
  });
});

describe("describeOrigin", () => {
  const prov = (derivation_type: "source" | "calculated" | "user_entered", source_format: string) => ({
    field_name: "x",
    derivation_type,
    source_format,
    source_field: null,
    source_value: null,
    source_unit: null,
    normalized_value: null,
    normalized_unit: null,
    calculation_method: null,
    calculation_version: null,
    created_at: "2026-06-01T10:00:00Z",
  });

  it("says where each value came from", () => {
    const r = record({
      provenance: {
        product_name: prov("user_entered", "user_input"),
        started_at: prov("source", "dji_kml"),
        area_treated_m2: prov("calculated", "flights"),
        application_date: prov("calculated", "dji_kml"),
      },
    });
    expect(describeOrigin(r, "product_name")).toBe("Entered");
    expect(describeOrigin(r, "started_at")).toBe("From flight");
    expect(describeOrigin(r, "area_treated_m2")).toBe("From flights (combined)");
    expect(describeOrigin(r, "application_date")).toBe("From flight (calculated)");
    expect(describeOrigin(r, "crop_name")).toBeNull();
  });

  it("names an area calculated within the parcel boundary", () => {
    const r = record({ provenance: { area_treated_m2: prov("calculated", "parcel_coverage") } });
    expect(describeOrigin(r, "area_treated_m2")).toBe("From flights, within the parcel (calculated)");
  });

  it("marks a quantity from flights as spray liquid", () => {
    const r = record({ provenance: { quantity_applied_value: prov("source", "dji_kml") } });
    expect(describeOrigin(r, "quantity_applied_value")).toBe("From flight - spray liquid");
  });

  it("names a parcel reference inherited from the property", () => {
    const r = record({ provenance: { parcel_reference: prov("user_entered", "property") } });
    expect(describeOrigin(r, "parcel_reference")).toBe("From the property");
  });
});
