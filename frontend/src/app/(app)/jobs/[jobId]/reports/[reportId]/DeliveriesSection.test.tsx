import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { ReportDelivery } from "@/lib/types";

const revokeReportLink = vi.fn();
vi.mock("./deliveryActions", () => ({ recordReportDelivery: vi.fn(), revokeReportLink }));

const { default: DeliveriesSection } = await import("./DeliveriesSection");

function delivery(overrides: Partial<ReportDelivery>): ReportDelivery {
  return {
    id: "d-1",
    report_id: "rep-1",
    job_id: "job-1",
    report_version: 1,
    pdf_sha256: "abc",
    channel: "share_link",
    recipient: "jansen@example.nl",
    note: null,
    sent_at: "2026-11-30T10:00:00Z",
    link_expires_at: "2026-12-14T10:00:00Z",
    link_status: "active",
    opened_at: null,
    last_opened_at: null,
    open_count: 0,
    revoked_at: null,
    created_by_user_id: null,
    created_at: "2026-11-30T10:00:00Z",
    ...overrides,
  };
}

describe("DeliveriesSection", () => {
  it("lists deliveries and offers revoking only for an active link", () => {
    render(
      <DeliveriesSection
        jobId="job-1"
        reportId="rep-1"
        deliveries={[
          delivery({}),
          delivery({ id: "d-2", recipient: "Maatschap Jansen", channel: "pdf_sent_by_operator", link_status: null, link_expires_at: null }),
          delivery({ id: "d-3", recipient: "oud@example.nl", link_status: "revoked" }),
        ]}
      />
    );
    expect(screen.getAllByText(/Not opened yet/)).toHaveLength(2);
    expect(screen.getByText(/^Link revoked/)).toBeInTheDocument();
    const buttons = screen.getAllByRole("button", { name: "Revoke link" });
    expect(buttons).toHaveLength(1);
    fireEvent.click(buttons[0]);
    expect(revokeReportLink).toHaveBeenCalledWith("job-1", "rep-1", "d-1");
  });

  it("asks for a send time only for deliveries made outside the platform", () => {
    render(<DeliveriesSection jobId="job-1" reportId="rep-1" deliveries={[]} />);
    expect(screen.queryByLabelText(/Sent at/)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Create link" })).toBeInTheDocument();
    fireEvent.change(screen.getByDisplayValue("Share link"), { target: { value: "handed_over" } });
    expect(screen.getByLabelText(/Sent at/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Record delivery" })).toBeInTheDocument();
  });
});
