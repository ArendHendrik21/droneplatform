import { describe, expect, it, vi, beforeEach } from "vitest";

vi.mock("next/cache", () => ({ revalidatePath: vi.fn() }));
const redirectMock = vi.fn((url: string) => {
  throw new Error(`NEXT_REDIRECT:${url}`);
});
vi.mock("next/navigation", () => ({ redirect: redirectMock }));

const backendFetchMock = vi.fn();
vi.mock("@/lib/backend", () => ({ backendFetch: (...args: unknown[]) => backendFetchMock(...args) }));

const { createJob } = await import("./actions");

describe("createJob", () => {
  beforeEach(() => {
    backendFetchMock.mockReset();
    redirectMock.mockClear();
  });

  it("sends customer/property/dossier fields, empty ones as null", async () => {
    backendFetchMock.mockResolvedValue({ id: "job-1", reference: "Ref" });
    const fd = new FormData();
    fd.set("reference", "Van Dijk - Field 12");
    fd.set("customer_id", "cust-1");
    fd.set("property_id", "prop-1");
    fd.set("service_requested", "Spraying");

    await expect(createJob(fd)).rejects.toThrow("NEXT_REDIRECT:/jobs/job-1");

    expect(backendFetchMock).toHaveBeenCalledWith(
      "/api/v1/jobs",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({
          reference: "Van Dijk - Field 12",
          customer_id: "cust-1",
          property_id: "prop-1",
          planned_date: null,
          service_requested: "Spraying",
          notes: null,
        }),
      })
    );
  });
});
