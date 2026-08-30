import { describe, expect, it, vi, beforeEach } from "vitest";

vi.mock("next/cache", () => ({ revalidatePath: vi.fn() }));

const backendFetchMock = vi.fn();
vi.mock("@/lib/backend", () => ({ backendFetch: (...args: unknown[]) => backendFetchMock(...args) }));

const { updateJob } = await import("./actions");

function formDataWith(fields: Record<string, string>): FormData {
  const fd = new FormData();
  for (const [key, value] of Object.entries(fields)) fd.set(key, value);
  return fd;
}

describe("updateJob", () => {
  beforeEach(() => {
    backendFetchMock.mockReset();
  });

  it("PATCHes all dossier fields, clearing a selection sends null", async () => {
    backendFetchMock.mockResolvedValue({});

    await updateJob("job-1", formDataWith({ reference: "Updated ref", notes: "Called customer" }));

    expect(backendFetchMock).toHaveBeenCalledWith(
      "/api/v1/jobs/job-1",
      expect.objectContaining({
        method: "PATCH",
        body: JSON.stringify({
          reference: "Updated ref",
          customer_id: null,
          property_id: null,
          planned_date: null,
          service_requested: null,
          notes: "Called customer",
        }),
      })
    );
  });

  it("rejects a blank reference", async () => {
    await expect(updateJob("job-1", formDataWith({ reference: "" }))).rejects.toThrow(
      /reference is required/i
    );
    expect(backendFetchMock).not.toHaveBeenCalled();
  });
});
