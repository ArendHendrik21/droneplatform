import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { ComplianceChecklist, ComplianceItem } from "@/lib/types";

vi.mock("./complianceActions", () => ({
  setComplianceInputs: vi.fn(async () => ({ error: null })),
  recordComplianceStatement: vi.fn(async () => ({ error: null })),
}));

import ComplianceSection from "./ComplianceSection";

function item(overrides: Partial<ComplianceItem>): ComplianceItem {
  return {
    rule_id: "it.enac.insurance",
    jurisdiction: "IT",
    track: "aviation",
    title: "Third-party liability insurance",
    requires: "The UAS operator holds adequate third-party liability insurance before flying.",
    source: "ENAC, obligations of the UAS operator",
    source_url: "https://www.enac.gov.it/?p=47712",
    rule_status: "in_force",
    last_checked: "2026-11-30",
    certainty: "proven",
    note: null,
    evidence_kinds: ["insurance"],
    state: "open",
    statement: null,
    candidate_documents: [
      { id: "d1", title: "RC droni", kind: "insurance", valid_until: "2027-12-31", is_current: true },
    ],
    ...overrides,
  };
}

const base: ComplianceChecklist = {
  job_id: "j1",
  location_code: "IT-52",
  location_label: "Italy · Toscana",
  work_type: "spraying_ppp",
  registration_country: "IT",
  missing: [],
  country_covered: true,
  open_count: 1,
  items: [],
  locations: { IT: "Italy", "IT-52": "Italy · Toscana" },
  work_types: ["reconnaissance", "spreading", "spraying_ppp", "spraying_other"],
};

describe("ComplianceSection", () => {
  it("shows what is missing before any rule can be selected", () => {
    render(
      <ComplianceSection
        jobId="j1"
        propertyId={null}
        checklist={{ ...base, location_code: null, work_type: null, missing: ["The kind of work is not set"] }}
      />
    );
    expect(screen.getByText("The kind of work is not set")).toHaveClass("text-warn");
    expect(screen.getByRole("combobox", { name: "Where the land is" })).toBeDisabled();
  });

  it("lists rules with source, state and evidence choices", () => {
    render(
      <ComplianceSection
        jobId="j1"
        propertyId="p1"
        checklist={{
          ...base,
          items: [
            item({}),
            item({
              rule_id: "it.ppp.drone-derogation",
              title: "Italian drone spraying trial",
              rule_status: "awaiting_implementation",
              note: "The implementing decree had not been published on the date checked.",
              state: "not_applicable",
              statement: {
                outcome: "not_applicable",
                note: "Research trial",
                document: null,
                created_at: "2026-11-30T20:00:00Z",
                verified_by_user_id: null,
                rule_changed_since: false,
              },
              candidate_documents: [],
            }),
          ],
        }}
      />
    );
    expect(screen.getByText("Not verified")).toHaveClass("text-warn");
    expect(screen.getByText("Not applicable", { selector: "span" })).toHaveClass("text-muted");
    expect(screen.getAllByRole("link", { name: "ENAC, obligations of the UAS operator" })[0]).toHaveAttribute(
      "href",
      "https://www.enac.gov.it/?p=47712"
    );
    expect(screen.getByText(/Awaiting its implementing act/)).toBeInTheDocument();
    expect(screen.getByText(/Set aside 30 Nov 2026: Research trial/)).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "RC droni (until 31 Dec 2027)", hidden: true })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Reopen" })).toBeInTheDocument();
  });
});
