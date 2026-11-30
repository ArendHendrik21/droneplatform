import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { JobCompletion } from "@/lib/types";

vi.mock("./completionActions", () => ({
  completeJob: vi.fn(async () => ({ error: null })),
  reopenJob: vi.fn(async () => ({ error: null })),
}));

import CompletionSection from "./CompletionSection";

const openJob: JobCompletion = {
  job_id: "j1",
  status: "open",
  checks: [
    { code: "flights", label: "Flight data", state: "done", text: "3 flight(s), 3 application" },
    { code: "quote", label: "Quote", state: "skipped", text: "Skipped: Vaste prijs" },
    { code: "report", label: "Customer report", state: "open", text: "No customer report" },
    { code: "invoice", label: "Invoice", state: "open", text: "No invoice" },
    { code: "observations", label: "Observations", state: "not_applicable", text: "None on this job" },
  ],
  current: null,
  history: [],
};

describe("CompletionSection", () => {
  it("lists every check and sends the open points as acknowledged", () => {
    const { container } = render(<CompletionSection jobId="j1" completion={openJob} />);
    expect(screen.getByText("Skipped: Vaste prijs")).toBeInTheDocument();
    expect(screen.getByText("No customer report")).toHaveClass("text-warn");
    expect(screen.getByRole("button", { name: "Complete with 2 open points" })).toBeInTheDocument();
    const acknowledged = Array.from(
      container.querySelectorAll<HTMLInputElement>('input[name="acknowledged"]')
    ).map((i) => i.value);
    expect(acknowledged).toEqual(["report", "invoice"]);
  });

  it("shows a completed job with what was open, and earlier reopenings", () => {
    const completed: JobCompletion = {
      ...openJob,
      status: "completed",
      current: {
        id: "c2",
        completed_at: "2026-11-30T18:00:00Z",
        completed_by_user_id: null,
        note: "Factuur volgt in januari",
        open_items: [{ code: "invoice", text: "Invoice: No invoice" }],
        reopened_at: null,
        reopened_by_user_id: null,
        reopen_reason: null,
      },
      history: [
        {
          id: "c1",
          completed_at: "2026-11-20T10:00:00Z",
          completed_by_user_id: null,
          note: null,
          open_items: [],
          reopened_at: "2026-11-25T10:00:00Z",
          reopened_by_user_id: null,
          reopen_reason: "Tweede bespuiting",
        },
      ],
    };
    render(<CompletionSection jobId="j1" completion={completed} />);
    expect(screen.getByRole("heading", { name: "Completed 30 Nov 2026" })).toBeInTheDocument();
    expect(screen.getByText("Invoice: No invoice")).toBeInTheDocument();
    expect(screen.getByText(/reopened 25 Nov 2026: Tweede bespuiting/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Complete/ })).not.toBeInTheDocument();
  });
});
