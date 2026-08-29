import { describe, expect, it, vi, beforeEach, afterAll } from "vitest";
import { attachRow } from "./actions";

vi.mock("next/cache", () => ({ revalidatePath: vi.fn() }));

const getSessionMock = vi.fn();
vi.mock("@/lib/supabase/server", () => ({
  createClient: async () => ({ auth: { getSession: getSessionMock } }),
}));

const originalBackendUrl = process.env.BACKEND_API_URL;
afterAll(() => {
  process.env.BACKEND_API_URL = originalBackendUrl;
});

function formDataWith(flightId: string): FormData {
  const fd = new FormData();
  fd.set("flight_id", flightId);
  return fd;
}

describe("attachRow", () => {
  beforeEach(() => {
    process.env.BACKEND_API_URL = "http://backend.test";
    getSessionMock.mockReset();
    getSessionMock.mockResolvedValue({ data: { session: { access_token: "test-token" } } });
    vi.stubGlobal("fetch", vi.fn());
  });

  it("requires a flight to be chosen before calling the backend", async () => {
    const result = await attachRow("job-1", "file-1", 0, { error: null }, new FormData());
    expect(result.error).toMatch(/choose which flight/i);
    expect(fetch).not.toHaveBeenCalled();
  });

  it("posts to the correct row-attach endpoint with the chosen flight", async () => {
    vi.mocked(fetch).mockResolvedValue(new Response(JSON.stringify({}), { status: 200 }));

    await attachRow("job-1", "file-1", 2, { error: null }, formDataWith("flight-a"));

    expect(fetch).toHaveBeenCalledWith(
      "http://backend.test/api/v1/flights/source-files/file-1/rows/2/attach",
      expect.objectContaining({
        method: "POST",
        headers: expect.objectContaining({ Authorization: "Bearer test-token" }),
        body: JSON.stringify({ flight_id: "flight-a" }),
      })
    );
  });

  it("surfaces a cross-job rejection from the backend clearly", async () => {
    vi.mocked(fetch).mockResolvedValue(
      new Response(
        JSON.stringify({ detail: "Target flight does not belong to the same job as this source file" }),
        { status: 400 }
      )
    );

    const result = await attachRow("job-1", "file-1", 0, { error: null }, formDataWith("flight-b"));

    expect(result.error).toBe("Target flight does not belong to the same job as this source file");
  });
});
