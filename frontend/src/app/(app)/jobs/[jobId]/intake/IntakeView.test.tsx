import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { IntakeSummary } from "@/lib/types";

vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: vi.fn() }) }));

import IntakeView from "./IntakeView";

const done: IntakeSummary = {
  job_id: "j1",
  since: "2026-12-01T08:00:00Z",
  done: true,
  files: [
    {
      id: "f1",
      original_filename: "a.kml",
      status: "succeeded",
      message: null,
    },
    {
      id: "f2",
      original_filename: "b.kml",
      status: "failed",
      message: "Not a DJI or XAG task file",
    },
  ],
  flights: {
    count: 3,
    application: 3,
    reconnaissance: 0,
    other: 0,
    first_day: "2026-05-12",
    last_day: "2026-05-12",
    days_from_file_names: true,
    aircraft: ["DJI Agras T50"],
    products: [],
    volume_liters: 120.5,
    flights_without_volume: 1,
    flight_ids: ["a", "b", "c"],
  },
  coverage: {
    status: "ok",
    parcel_area_m2: 150000,
    covered_m2: 142000,
    coverage_percentage: 94.67,
  },
  open_points: [
    {
      code: "compliance",
      label: "Compliance checklist",
      text: "The kind of work is not set",
    },
    { code: "invoice", label: "Invoice", text: "No invoice" },
  ],
};

describe("IntakeView", () => {
  it("tells what was read, what it covers and what is still open", () => {
    render(
      <IntakeView
        summary={done}
        jobId="j1"
        jobReference="2026-041"
        propertyName="Kavel Dronten"
        refused={["c.kml: Too large"]}
      />,
    );
    expect(
      screen.getByRole("heading", { level: 1, name: "3 flights read" }),
    ).toBeInTheDocument();
    expect(
      screen.getByText("12 May 2026* · DJI Agras T50 · 3 application"),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Kavel Dronten: .* of .* covered/),
    ).toBeInTheDocument();
    expect(
      screen.getByText("120.5 l applied (1 flight without a volume)"),
    ).toBeInTheDocument();
    expect(screen.getByText("Not a DJI or XAG task file")).toHaveClass(
      "text-warn",
    );
    expect(screen.getByText("c.kml: Too large")).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Compliance checklist" }),
    ).toHaveAttribute("href", "/jobs/j1#compliance");
    expect(screen.getByRole("link", { name: "Invoice" })).toHaveAttribute(
      "href",
      "/jobs/j1#commercial",
    );
  });

  it("shows progress per file while reading", () => {
    render(
      <IntakeView
        summary={{
          ...done,
          done: false,
          files: [
            {
              id: "f1",
              original_filename: "a.kml",
              status: "running",
              message: null,
            },
          ],
        }}
        jobId="j1"
        jobReference="2026-041"
        propertyName={null}
        refused={[]}
      />,
    );
    expect(
      screen.getByRole("heading", { level: 1, name: "Reading 0 of 1 file…" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Reading")).toBeInTheDocument();
    expect(
      screen.queryByText("Still open in this dossier"),
    ).not.toBeInTheDocument();
  });
});
