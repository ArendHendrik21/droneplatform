import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { JobFile } from "@/lib/types";
import DossierSection, { fileDetails } from "./DossierSection";

const base: JobFile = {
  kind: "document",
  id: "d1",
  label: "Polis 2026",
  filename: "polis.pdf",
  sha256: "a".repeat(64),
  size_bytes: 2048,
  created_at: "2026-12-01T10:00:00Z",
  state: "current",
  note: "insurance, organization",
  href: "/api/documents/d1/file",
};

describe("DossierSection", () => {
  it("groups files by kind with download links and the dossier download", () => {
    render(
      <DossierSection
        jobId="j1"
        files={[
          base,
          { ...base, id: "s1", kind: "flight_source", label: "a.kml", filename: "a.kml", note: null, href: "/x" },
        ]}
      />,
    );
    expect(screen.getByRole("heading", { name: /Flight source files/ })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Polis 2026" })).toHaveAttribute("href", "/api/documents/d1/file");
    expect(screen.getByRole("link", { name: "Download complete dossier (.zip)" })).toHaveAttribute(
      "href",
      "/api/jobs/j1/dossier",
    );
  });

  it("says when there is nothing yet", () => {
    render(<DossierSection jobId="j1" files={[]} />);
    expect(screen.getByText("No files yet.")).toBeInTheDocument();
  });

  it("names the state of a file that is no longer current and leaves out what is unknown", () => {
    expect(fileDetails({ ...base, state: "superseded", size_bytes: null })).toBe(
      "polis.pdf · insurance, organization · superseded",
    );
    expect(fileDetails({ ...base, label: "polis.pdf", note: null, size_bytes: null })).toBe("");
  });
});
