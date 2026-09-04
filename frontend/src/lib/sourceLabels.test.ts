import { describe, expect, it } from "vitest";
import { describeFlightType, describeMatchStatus, describeSourceFormat, describeSourceRole } from "./sourceLabels";

describe("describeSourceRole", () => {
  it("labels a primary file as the flight log", () => {
    expect(describeSourceRole("primary")).toBe("Flight log");
  });

  it("labels an enrichment file as additional details", () => {
    expect(describeSourceRole("enrichment")).toBe("Additional details");
  });
});

describe("describeMatchStatus", () => {
  it("labels a matched row as added to the flight", () => {
    expect(describeMatchStatus("matched")).toBe("Added to flight");
  });

  it("flags ambiguous rows as needing review", () => {
    expect(describeMatchStatus("ambiguous")).toContain("review");
  });

  it("flags unmatched rows as needing review", () => {
    expect(describeMatchStatus("unmatched")).toContain("review");
  });
});

describe("describeFlightType", () => {
  it("labels reconnaissance and application distinctly", () => {
    expect(describeFlightType("reconnaissance")).toBe("Reconnaissance");
    expect(describeFlightType("application")).toBe("Application");
  });
});

describe("describeSourceFormat", () => {
  it("never invents a manufacturer for an unknown/in-progress format", () => {
    expect(describeSourceFormat("unknown")).toBe("Processing...");
  });

  it("describes every known DJI/XAG format", () => {
    expect(describeSourceFormat("dji_kml")).toContain("DJI");
    expect(describeSourceFormat("dji_kmz")).toContain("DJI");
    expect(describeSourceFormat("dji_xlsx")).toContain("DJI");
    expect(describeSourceFormat("xag_kml")).toContain("XAG");
    expect(describeSourceFormat("xag_kmz")).toContain("XAG");
  });
});
