import { describe, expect, it } from "vitest";
import { observationPayloadFromForm } from "./observations";

const ID = "3f1c2b8e-5a7d-4e2f-9b61-0c4d8a7e6f12";

function form(fields: Record<string, string>): FormData {
  const fd = new FormData();
  for (const [k, v] of Object.entries(fields)) fd.set(k, v);
  return fd;
}

const valid = {
  id: ID,
  lng: "5.735",
  lat: "52.548",
  observed_at: "2026-06-01T07:15:00.000Z",
  category: "damage",
  severity: "medium",
  description: "  Wildschade langs de sloot  ",
};

describe("observationPayloadFromForm", () => {
  it("keeps the device id, the picked point and the device's moment of observation", () => {
    expect(observationPayloadFromForm(form(valid), { propertyId: "prop-1", jobId: "job-1" })).toEqual({
      id: ID,
      property_id: "prop-1",
      job_id: "job-1",
      geometry: { type: "Point", coordinates: [5.735, 52.548] },
      observed_at: "2026-06-01T07:15:00.000Z",
      category: "damage",
      description: "Wildschade langs de sloot",
      severity: "medium",
    });
  });

  it("sends no severity when none was chosen", () => {
    const payload = observationPayloadFromForm(form({ ...valid, severity: "" }), { propertyId: "p", jobId: null });
    expect(payload.severity).toBeNull();
    expect(payload.job_id).toBeNull();
  });

  it("refuses an entry without a spot, a description or an id", () => {
    const ctx = { propertyId: "p", jobId: null };
    expect(() => observationPayloadFromForm(form({ ...valid, lng: "" }), ctx)).toThrow(/Pick the spot/);
    expect(() => observationPayloadFromForm(form({ ...valid, description: " " }), ctx)).toThrow(/Describe/);
    expect(() => observationPayloadFromForm(form({ ...valid, id: "x" }), ctx)).toThrow(/id/);
    expect(() => observationPayloadFromForm(form({ ...valid, category: "disease" }), ctx)).toThrow(/category/);
  });
});
