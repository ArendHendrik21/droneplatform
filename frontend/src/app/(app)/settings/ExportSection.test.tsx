import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("./exportActions", () => ({ requestOrganizationExport: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: vi.fn() }) }));

import ExportSection, { describeExport, describeLeftOut } from "./ExportSection";
import type { OrganizationExport } from "@/lib/types";

const ready: OrganizationExport = {
  id: "e1",
  created_at: "2026-12-01T10:00:00Z",
  status: "ready",
  finished_at: "2026-12-01T10:01:00Z",
  sha256: "a".repeat(64),
  size_bytes: 2 * 1024 * 1024,
  summary: { jobs: 3, files: 40, files_left_out: [] },
  error: null,
};

describe("ExportSection", () => {
  it("links a ready export and offers a new one", () => {
    render(<ExportSection exports={[ready]} />);
    expect(screen.getByRole("link", { name: /3 jobs, 40 files/ })).toHaveAttribute(
      "href",
      "/api/organization/exports/e1/file",
    );
    expect(screen.getByRole("button", { name: "Prepare export" })).toBeEnabled();
  });

  it("waits while one is being prepared and names files left out", () => {
    render(
      <ExportSection
        exports={[
          { ...ready, id: "e2", status: "pending", summary: null, size_bytes: null },
          {
            ...ready,
            summary: {
              jobs: 1,
              files: 2,
              files_left_out: [{ id: "f", label: "Polis", reason: "not found in storage" }],
            },
          },
        ]}
      />,
    );
    expect(screen.getByRole("button", { name: "Being prepared" })).toBeDisabled();
    expect(
      screen.getByText("Not included: 1 file not found in storage. The manifest in the archive names each one."),
    ).toBeInTheDocument();
  });

  it("groups files left out by reason", () => {
    expect(
      describeLeftOut([
        { reason: "not found in storage" },
        { reason: "not found in storage" },
        { reason: "stored file does not match its recorded checksum" },
      ]),
    ).toBe(
      "Not included: 2 files not found in storage; 1 file not matching the recorded checksum. The manifest in the archive names each one.",
    );
  });

  it("describes a failed export", () => {
    expect(describeExport({ ...ready, status: "failed", error: "OSError" })).toContain("failed (OSError)");
  });
});
