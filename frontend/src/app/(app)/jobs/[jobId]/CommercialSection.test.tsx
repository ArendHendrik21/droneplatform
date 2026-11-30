import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { CommercialDocument, CommercialSummary } from "@/lib/types";

vi.mock("./commercialActions", () => ({
  cancelInvoice: vi.fn(),
  createInvoice: vi.fn(),
  createQuote: vi.fn(),
  creditInvoice: vi.fn(),
  decideQuote: vi.fn(),
  markInvoicePaid: vi.fn(),
  saveInvoice: vi.fn(),
  saveQuote: vi.fn(),
  skipQuote: vi.fn(),
  unskipQuote: vi.fn(),
}));

const { default: CommercialSection } = await import("./CommercialSection");

function doc(overrides: Partial<CommercialDocument>): CommercialDocument {
  return {
    id: "d-1",
    job_id: "job-1",
    kind: "quote",
    status: "accepted",
    number: "O-2026-0001",
    issue_date: "2026-11-30",
    valid_until: null,
    due_date: null,
    terms: null,
    notes: null,
    lines: [],
    parties: null,
    subtotal_cents: 75000,
    vat_cents: 15750,
    total_cents: 90750,
    vat_by_rate: {},
    area_m2: 150000,
    area_basis: null,
    quote_id: null,
    pdf_ready: true,
    decided_at: null,
    paid_at: null,
    created_at: "2026-11-30T10:00:00Z",
    credits_invoice_id: null,
    credits_invoice_number: null,
    credited_cents: 0,
    ...overrides,
  };
}

const base: CommercialSummary = {
  quotes: [doc({})],
  invoices: [doc({ id: "i-1", kind: "invoice", status: "issued", number: "F-2026-0001", area_m2: 57500, area_basis: "executed" })],
  quoted: { area_m2: 150000, source: "accepted", document_ids: ["d-1"] },
  executed: { area_m2: 57500, source: "parcel_coverage", document_ids: [] },
  invoiced: { area_m2: 57500, source: "issued_invoices", document_ids: ["i-1"] },
  warnings: [{ code: "quoted_vs_executed", text: "Executed area differs from the quote" }],
  quote_skipped: false,
  quote_skip_reason: null,
  missing_billing_details: [],
};

describe("CommercialSection", () => {
  it("shows quoted, executed and invoiced area side by side and flags the difference", () => {
    render(<CommercialSection jobId="job-1" summary={base} />);
    expect(screen.getByText("15.00 ha")).toBeInTheDocument();
    expect(screen.getAllByText("5.75 ha")).toHaveLength(2);
    expect(screen.getByText("Executed area differs from the quote")).toBeInTheDocument();
    expect(screen.getByText("O-2026-0001")).toBeInTheDocument();
    expect(screen.getByText(/F-2026-0001/)).toBeInTheDocument();
    expect(screen.getByText(/executed area\)/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Mark paid" })).toBeInTheDocument();
  });

  it("points to Settings when billing details are missing, and shows a recorded skip", () => {
    render(
      <CommercialSection
        jobId="job-1"
        summary={{
          ...base,
          quotes: [],
          quote_skipped: true,
          quote_skip_reason: "Vaste seizoensprijs",
          missing_billing_details: ["iban", "kvk_number"],
        }}
      />
    );
    expect(screen.getByText(/IBAN, KvK number/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Settings" })).toHaveAttribute("href", "/settings");
    expect(screen.getByText(/No quote for this job: Vaste seizoensprijs/)).toBeInTheDocument();
  });

  it("offers a credit on an issued invoice and shows what a credit corrects", () => {
    render(
      <CommercialSection
        jobId="job-1"
        summary={{
          ...base,
          invoices: [
            doc({
              id: "i-2", kind: "invoice", status: "issued", number: "F-2026-0002", total_cents: -9075,
              area_m2: null, credits_invoice_id: "i-1", credits_invoice_number: "F-2026-0001",
            }),
            doc({ id: "i-1", kind: "invoice", status: "issued", number: "F-2026-0001", credited_cents: 9075 }),
          ],
        }}
      />
    );
    expect(screen.getByText(/credit for F-2026-0001/)).toBeInTheDocument();
    expect(screen.getByText(/-€ 90,75 incl. VAT/)).toBeInTheDocument();
    expect(screen.getByText(/€ 90,75 credited/)).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Credit" })).toHaveLength(1);
    expect(screen.getByRole("button", { name: "Mark settled" })).toBeInTheDocument();
  });
});
