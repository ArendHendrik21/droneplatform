import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("next/cache", () => ({ revalidatePath: vi.fn() }));

class FakeBackendError extends Error {
  constructor(
    public status: number,
    public body: unknown
  ) {
    super(`Backend request failed with status ${status}`);
  }
}
const backendFetchMock = vi.fn();
vi.mock("@/lib/backend", () => ({
  backendFetch: (...args: unknown[]) => backendFetchMock(...args),
  BackendError: FakeBackendError,
}));

const { createApplicationRecord, updateApplicationRecord, voidApplicationRecord } = await import(
  "./applicationRecordActions"
);

const initial = { error: null, notes: [], saved: false };

function formDataWith(fields: Record<string, string>): FormData {
  const fd = new FormData();
  for (const [key, value] of Object.entries(fields)) fd.set(key, value);
  return fd;
}

describe("application record actions", () => {
  beforeEach(() => {
    backendFetchMock.mockReset();
  });

  it("creates with prefill and returns the backend's prefill notes", async () => {
    backendFetchMock.mockResolvedValue({ prefill_notes: ["Area treated: not available on 1 of 2"] });
    const state = await createApplicationRecord(
      "job-1",
      initial,
      formDataWith({ prefill_from_flights: "on", f_authorisation_number: "12345 N" })
    );
    expect(state).toEqual({ error: null, notes: ["Area treated: not available on 1 of 2"], saved: true });
    expect(backendFetchMock).toHaveBeenCalledWith(
      "/api/v1/jobs/job-1/application-records",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ authorisation_number: "12345 N", prefill_from_flights: true }),
      })
    );
  });

  it("turns a validation error into a readable message", async () => {
    backendFetchMock.mockRejectedValue(
      new FakeBackendError(422, {
        detail: [{ loc: ["body", "growth_stage_bbch"], msg: "BBCH stage must be two digits" }],
      })
    );
    const state = await createApplicationRecord("job-1", initial, formDataWith({ f_growth_stage_bbch: "x" }));
    expect(state.error).toBe("growth_stage_bbch: BBCH stage must be two digits");
    expect(state.saved).toBe(false);
  });

  it("does not call the backend when nothing changed", async () => {
    const state = await updateApplicationRecord(
      "job-1",
      "rec-1",
      initial,
      formDataWith({ f_crop_name: "Wheat", orig_crop_name: "Wheat" })
    );
    expect(state.notes).toEqual(["Nothing changed"]);
    expect(backendFetchMock).not.toHaveBeenCalled();
  });

  it("PATCHes only the changed field", async () => {
    backendFetchMock.mockResolvedValue({});
    await updateApplicationRecord(
      "job-1",
      "rec-1",
      initial,
      formDataWith({ f_crop_name: "Barley", orig_crop_name: "Wheat", f_equipment: "T50", orig_equipment: "T50" })
    );
    expect(backendFetchMock).toHaveBeenCalledWith(
      "/api/v1/application-records/rec-1",
      expect.objectContaining({ method: "PATCH", body: JSON.stringify({ crop_name: "Barley" }) })
    );
  });

  it("requires a reason to void", async () => {
    const state = await voidApplicationRecord("job-1", "rec-1", initial, formDataWith({ reason: " " }));
    expect(state.error).toMatch(/reason/i);
    expect(backendFetchMock).not.toHaveBeenCalled();

    backendFetchMock.mockResolvedValue({});
    const ok = await voidApplicationRecord("job-1", "rec-1", initial, formDataWith({ reason: "Entered twice" }));
    expect(ok.saved).toBe(true);
    expect(backendFetchMock).toHaveBeenCalledWith(
      "/api/v1/application-records/rec-1/void",
      expect.objectContaining({ body: JSON.stringify({ reason: "Entered twice" }) })
    );
  });
});
