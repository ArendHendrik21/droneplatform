import { describe, expect, it, vi, beforeEach, afterAll } from "vitest";
import { reprocessFlight } from "./actions";

const getSessionMock = vi.fn();
vi.mock("@/lib/supabase/server", () => ({
  createClient: async () => ({ auth: { getSession: getSessionMock } }),
}));

const originalBackendUrl = process.env.BACKEND_API_URL;
afterAll(() => {
  process.env.BACKEND_API_URL = originalBackendUrl;
});

describe("reprocessFlight", () => {
  beforeEach(() => {
    process.env.BACKEND_API_URL = "http://backend.test";
    getSessionMock.mockReset();
    getSessionMock.mockResolvedValue({ data: { session: { access_token: "test-token" } } });
    vi.stubGlobal("fetch", vi.fn());
  });

  it("returns an auth error without calling the backend when there is no session", async () => {
    getSessionMock.mockResolvedValue({ data: { session: null } });
    const result = await reprocessFlight("flight-1", { error: null, runId: null, status: null });
    expect(result.error).toBe("Not authenticated.");
    expect(fetch).not.toHaveBeenCalled();
  });

  it("posts to the reprocess endpoint with the bearer token and returns the new run", async () => {
    vi.mocked(fetch).mockResolvedValue(
      new Response(
        JSON.stringify({
          flight_id: "flight-1",
          source_file_id: "file-1",
          processing_run: { id: "run-1", status: "pending" },
        }),
        { status: 202 }
      )
    );

    const result = await reprocessFlight("flight-1", { error: null, runId: null, status: null });

    expect(fetch).toHaveBeenCalledWith(
      "http://backend.test/api/v1/flights/flight-1/reprocess",
      expect.objectContaining({
        method: "POST",
        headers: { Authorization: "Bearer test-token" },
      })
    );
    expect(result).toEqual({ error: null, runId: "run-1", status: "pending" });
  });

  it("treats a 409 as the already-active run, not a user-facing error", async () => {
    vi.mocked(fetch).mockResolvedValue(
      new Response(
        JSON.stringify({
          detail: { message: "already in progress", processing_run_id: "run-existing", status: "running" },
        }),
        { status: 409 }
      )
    );

    const result = await reprocessFlight("flight-1", { error: null, runId: null, status: null });

    expect(result.error).toBeNull();
    expect(result.runId).toBe("run-existing");
    expect(result.status).toBe("running");
  });

  it("surfaces the backend's error message on other failures", async () => {
    vi.mocked(fetch).mockResolvedValue(
      new Response(JSON.stringify({ detail: "Flight not found" }), { status: 404 })
    );

    const result = await reprocessFlight("flight-1", { error: null, runId: null, status: null });

    expect(result.error).toBe("Flight not found");
    expect(result.runId).toBeNull();
  });
});
