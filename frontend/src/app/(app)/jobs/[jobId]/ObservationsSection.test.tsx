import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { Observation } from "@/lib/types";

const reviewObservation = vi.fn();
vi.mock("./photoActions", () => ({
  uploadObservationPhoto: vi.fn(async () => ({ error: null })),
  withdrawObservationPhoto: vi.fn(async () => ({ error: null })),
}));
vi.mock("./observationActions", () => ({ recordObservation: vi.fn(), reviewObservation }));
// MapLibre needs WebGL; the picker is covered by the map layer tests.
vi.mock("@/components/LocationPicker", () => ({ default: () => <div data-testid="picker" /> }));

const { default: ObservationsSection } = await import("./ObservationsSection");

function observation(overrides: Partial<Observation>): Observation {
  return {
    id: "o-1",
    property_id: "prop-1",
    job_id: "job-1",
    geometry: { type: "Point", coordinates: [5.7, 52.5] },
    observed_at: "2026-06-01T07:15:00Z",
    category: "damage",
    description: "Wildschade langs de sloot",
    severity: "medium",
    origin: "operator_manual",
    status: "accepted",
    signed_by_user_id: "u-1",
    signed_at: "2026-06-01T07:16:00Z",
    review_note: null,
    follow_up_flight_id: null,
    follow_up_application_record_id: null,
    created_at: "2026-06-01T07:16:00Z",
    updated_at: "2026-06-01T07:16:00Z",
    ...overrides,
  };
}

describe("ObservationsSection", () => {
  it("lists signed findings and keeps proposals apart until reviewed", () => {
    render(
      <ObservationsSection
        jobId="job-1"
        propertyId="prop-1"
        boundary={null}
        observations={[
          observation({}),
          observation({
            id: "o-2",
            origin: "system_proposed",
            status: "proposed",
            category: "crop_condition",
            description: "NDVI 0,21 lager dan gemiddeld",
            signed_by_user_id: null,
            signed_at: null,
          }),
        ]}
      />
    );
    expect(screen.getByText("Wildschade langs de sloot")).toBeInTheDocument();
    expect(screen.getByText("Signed")).toBeInTheDocument();
    expect(screen.getByText("Proposals to review")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Accept" }));
    expect(reviewObservation).toHaveBeenCalledWith("job-1", "o-2", "accepted");
  });

  it("asks for a property first", () => {
    render(<ObservationsSection jobId="job-1" propertyId={null} boundary={null} observations={[]} />);
    expect(screen.getByText(/Link a property/)).toBeInTheDocument();
  });
});
