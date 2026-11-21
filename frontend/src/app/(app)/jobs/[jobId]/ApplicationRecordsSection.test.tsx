import { render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { ApplicationRecord } from "@/lib/types";

vi.mock("./applicationRecordActions", () => ({
  createApplicationRecord: vi.fn(),
  updateApplicationRecord: vi.fn(),
  voidApplicationRecord: vi.fn(),
}));

const { default: ApplicationRecordsSection } = await import("./ApplicationRecordsSection");

function record(overrides: Partial<ApplicationRecord>): ApplicationRecord {
  return {
    id: "rec-1",
    job_id: "job-1",
    type_of_use: "surface_area",
    product_name: "Example Fungicide",
    authorisation_number: null,
    application_date: "2026-06-01",
    started_at: "2026-06-01T06:30:00Z",
    time_zone: "Europe/Amsterdam",
    dose_value: null,
    dose_unit: null,
    parcel_reference: null,
    area_treated_m2: 25000,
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
    missing_fields: ["authorisation_number", "dose_value", "dose_unit", "parcel_reference", "crop_name"],
    check_label_fields: ["growth_stage_bbch"],
    provenance: {
      area_treated_m2: {
        field_name: "area_treated_m2",
        derivation_type: "calculated",
        source_format: "dji_kml",
        source_field: "flight:f1.covered_area_m2",
        source_value: "25000",
        source_unit: "m2",
        normalized_value: "25000",
        normalized_unit: "m2",
        calculation_method: "copied from flight",
        calculation_version: 1,
        created_at: "2026-06-01T10:00:00Z",
      },
    },
    prefill_notes: [],
    ...overrides,
  };
}

describe("ApplicationRecordsSection", () => {
  it("shows values with their origin, empty fields as 'Not entered', and completeness", () => {
    render(<ApplicationRecordsSection jobId="job-1" records={[record({})]} applicationFlightCount={1}
        organizationTimeZone="Europe/Amsterdam" />);

    expect(screen.getByText("2.5 ha")).toBeInTheDocument();
    expect(screen.getByText("(From flight (calculated))")).toBeInTheDocument();
    // 06:30 UTC shown as Amsterdam local time.
    expect(screen.getByText("2026-06-01 08:30")).toBeInTheDocument();
    // dose_unit is counted with dose_value, not twice.
    expect(screen.getByText("4 required fields empty")).toBeInTheDocument();
    expect(screen.getByText(/Still empty: Authorisation number, Dose, Parcel reference, Crop\./)).toBeInTheDocument();
    expect(screen.getByText(/Growth stage \(BBCH\) is required only if the label states it/)).toBeInTheDocument();
    expect(screen.getAllByText("Not entered").length).toBeGreaterThan(0);

    const csv = screen.getByRole("link", { name: "Customer copy (CSV)" });
    expect(csv).toHaveAttribute("href", "/api/jobs/job-1/application-records/export?format=csv");
  });

  it("shows a voided record with its reason, without edit controls or export links", () => {
    render(
      <ApplicationRecordsSection
        jobId="job-1"
        records={[record({ voided_at: "2026-06-02T10:00:00Z", void_reason: "Entered twice" })]}
        applicationFlightCount={0}
        organizationTimeZone="Europe/Amsterdam"
      />
    );
    const item = screen.getByText("Voided: Entered twice").closest("li")!;
    expect(within(item).queryByText("Edit or void")).toBeNull();
    expect(screen.queryByRole("link", { name: /Customer copy/ })).toBeNull();
  });

  it("offers prefill only when the job has application flights", () => {
    const { unmount } = render(
      <ApplicationRecordsSection jobId="job-1" records={[]} applicationFlightCount={2}
        organizationTimeZone="Europe/Amsterdam" />
    );
    expect(screen.getByLabelText(/Fill in what the flights in this job can supply/)).toBeChecked();
    unmount();

    render(<ApplicationRecordsSection jobId="job-1" records={[]} applicationFlightCount={0}
        organizationTimeZone="Europe/Amsterdam" />);
    expect(screen.queryByLabelText(/Fill in what the flights/)).toBeNull();
  });

  it("shows a record in its own zone and a new record in the organization's", () => {
    render(
      <ApplicationRecordsSection
        jobId="job-1"
        records={[record({ time_zone: "Europe/Athens" })]}
        applicationFlightCount={0}
        organizationTimeZone="Europe/Lisbon"
      />
    );
    // 06:30 UTC is 09:30 in Athens.
    expect(screen.getByText("2026-06-01 09:30")).toBeInTheDocument();
    expect(screen.getByLabelText(/Start time \(Athens\)/)).toBeInTheDocument();
    expect(screen.getByLabelText(/Start time \(Lisbon\)/)).toBeInTheDocument();
  });
});
