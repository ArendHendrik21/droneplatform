import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { CustomerReportSummary } from "@/lib/types";

const refresh = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh }) }));
vi.mock("./reportActions", () => ({ createCustomerReport: vi.fn() }));

const { default: CustomerReportsSection } = await import("./CustomerReportsSection");

function report(overrides: Partial<CustomerReportSummary>): CustomerReportSummary {
  return {
    id: "rep-1",
    job_id: "job-1",
    version: 1,
    status: "ready",
    excluded_sections: [],
    operator_note: null,
    language: "nl",
    created_at: "2026-11-30T10:00:00Z",
    created_by_user_id: null,
    generated_at: "2026-11-30T10:00:05Z",
    pdf_sha256: "abc",
    pdf_size_bytes: 1000,
    processing_run_id: "run-1",
    error: null,
    ...overrides,
  };
}

describe("CustomerReportsSection", () => {
  it("lists versions with preview and PDF links for ready ones", () => {
    render(
      <CustomerReportsSection
        jobId="job-1"
        reports={[
          report({ id: "rep-2", version: 2, excluded_sections: [{ section: "coverage", reason: "x" }] }),
          report({ id: "rep-1", version: 1, status: "failed", error: { message: "Het rapport kon niet worden gemaakt." } }),
        ]}
      />
    );
    expect(screen.getByText(/left out: Coverage and map/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Preview" })).toHaveAttribute("href", "/jobs/job-1/reports/rep-2");
    expect(screen.getByRole("link", { name: "PDF" })).toHaveAttribute("href", "/api/reports/rep-2/pdf");
    expect(screen.getByText("Failed")).toBeInTheDocument();
    expect(screen.getByText(/kon niet worden gemaakt/)).toBeInTheDocument();
  });

  it("asks for an internal reason only when a section is left out", () => {
    render(<CustomerReportsSection jobId="job-1" reports={[]} />);
    expect(screen.queryByPlaceholderText(/Why left out/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByLabelText("Flights"));
    expect(screen.getByPlaceholderText(/Why left out/)).toHaveAttribute("name", "reason_flights");
  });

  it("disables a new request and keeps refreshing while a version is generating", () => {
    vi.useFakeTimers();
    render(<CustomerReportsSection jobId="job-1" reports={[report({ status: "generating" })]} />);
    expect(screen.getByRole("button", { name: "Generate report" })).toBeDisabled();
    vi.advanceTimersByTime(3100);
    expect(refresh).toHaveBeenCalled();
    vi.useRealTimers();
  });

  it("starts in the customer's report language and names the language of each version", () => {
    render(
      <CustomerReportsSection
        jobId="job-1"
        reports={[report({ language: "it" })]}
        defaultLanguage="it"
      />
    );
    expect(screen.getByText(/Italiano/, { selector: "p" })).toBeInTheDocument();
    expect(screen.getByLabelText("Language")).toHaveValue("it");
  });
});
