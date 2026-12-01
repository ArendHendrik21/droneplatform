import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { StoredDocument } from "@/lib/types";

vi.mock("./actions", () => ({
  uploadDocument: vi.fn(async () => ({ error: null })),
  uploadDocumentVersion: vi.fn(async () => ({ error: null })),
  withdrawDocument: vi.fn(async () => ({ error: null })),
}));

import DocumentsSection from "./DocumentsSection";

function doc(overrides: Partial<StoredDocument>): StoredDocument {
  return {
    id: "d1",
    scope: "organization",
    customer_id: null,
    job_id: null,
    kind: "insurance",
    title: "Aansprakelijkheid UAS",
    reference: "POL-123",
    issued_by: "Allianz",
    valid_from: null,
    valid_until: "2026-12-31",
    notes: null,
    original_filename: "polis.pdf",
    mime_type: "application/pdf",
    size_bytes: 120_000,
    sha256_checksum: "a".repeat(64),
    uploaded_by_user_id: null,
    created_at: "2026-11-30T10:00:00Z",
    supersedes_id: null,
    superseded_by_id: null,
    withdrawn_at: null,
    withdrawn_reason: null,
    is_current: true,
    ...overrides,
  };
}

describe("DocumentsSection", () => {
  it("lists documents with a download link, details and validity", () => {
    render(
      <DocumentsSection
        title="Permits, certificates and insurance"
        documents={[
          doc({}),
          doc({
            id: "d2",
            kind: "authorization",
            title: "Operational authorisation",
            valid_until: "2026-01-31",
            issued_by: null,
            reference: null,
          }),
        ]}
        target={{ path: "/settings" }}
        kinds={["insurance", "authorization"]}
        today="2026-11-30"
      />,
    );
    expect(
      screen.getByRole("link", { name: "Aansprakelijkheid UAS" }),
    ).toHaveAttribute("href", "/api/documents/d1/file");
    expect(
      screen.getByText("Insurance · Allianz · POL-123 · polis.pdf, 117 KB"),
    ).toBeInTheDocument();
    expect(screen.getByText("Valid until 31 Dec 2026")).toHaveClass("text-muted");
    expect(screen.getByText("Expired 31 Jan 2026")).toHaveClass("text-warn");
    expect(screen.getAllByText("New version")).toHaveLength(2);
  });

  it("says when there is nothing yet and offers only the kinds that fit", () => {
    render(
      <DocumentsSection
        title="Documents"
        documents={[]}
        target={{ jobId: "j1", path: "/jobs/j1" }}
        kinds={["notification", "product_label"]}
        today="2026-11-30"
      />,
    );
    expect(screen.getByText("No documents yet.")).toBeInTheDocument();
    const options = screen
      .getAllByRole("option", { hidden: true })
      .map((o) => o.textContent);
    expect(options).toEqual(["Notification (e.g. SCIA)", "Product label"]);
  });

  it("offers the calendar file only where asked", () => {
    const props = { title: "Documents", documents: [], target: { path: "/settings" }, kinds: [], today: "2026-11-30" };
    const { rerender } = render(<DocumentsSection {...props} />);
    expect(screen.queryByRole("link", { name: /calendar/ })).toBeNull();
    rerender(<DocumentsSection {...props} calendarLink />);
    expect(screen.getByRole("link", { name: "Download the end dates for your calendar" })).toHaveAttribute(
      "href",
      "/api/documents/calendar",
    );
  });
});
