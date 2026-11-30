import { describe, expect, it, vi, beforeEach, afterAll } from "vitest";
import { applyFlightBoundaryToProperty, reprocessFlight, setFlightType } from "./actions";

const getSessionMock = vi.fn();
vi.mock("@/lib/supabase/server", () => ({
  createClient: async () => ({ auth: { getSession: getSessionMock } }),
}));

// actions.ts also imports backendFetch (for applyFlightBoundaryToProperty),
// which pulls in `import "server-only"` - that throws outside a real
// Next.js server-component render, so mock the module rather than let it load.
const backendFetchMock = vi.fn();
vi.mock("@/lib/backend", () => ({ backendFetch: (...args: unknown[]) => backendFetchMock(...args) }));
vi.mock("next/cache", () => ({ revalidatePath: vi.fn() }));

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

describe("applyFlightBoundaryToProperty", () => {
  beforeEach(() => {
    backendFetchMock.mockReset();
  });

  it("posts to the derive-from-flight endpoint for the given property", async () => {
    backendFetchMock.mockResolvedValue({ id: "boundary-1" });

    await applyFlightBoundaryToProperty("flight-1", "prop-1");

    expect(backendFetchMock).toHaveBeenCalledWith(
      "/api/v1/properties/prop-1/boundary/derive-from-flight",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ flight_id: "flight-1" }),
      })
    );
  });
});

describe("setFlightType", () => {
  beforeEach(() => {
    process.env.BACKEND_API_URL = "http://backend.test";
    getSessionMock.mockReset();
    getSessionMock.mockResolvedValue({ data: { session: { access_token: "test-token" } } });
    vi.stubGlobal("fetch", vi.fn());
  });

  it("puts the chosen type and returns the reprocess run", async () => {
    vi.mocked(fetch).mockResolvedValue(
      new Response(
        JSON.stringify({ flight_id: "flight-1", source_file_id: "file-1", processing_run: { id: "run-3", status: "pending" } }),
        { status: 202 }
      )
    );
    const fd = new FormData();
    fd.set("flight_type", "reconnaissance");

    const result = await setFlightType("flight-1", { error: null, runId: null, status: null }, fd);

    expect(fetch).toHaveBeenCalledWith(
      "http://backend.test/api/v1/flights/flight-1/flight-type",
      expect.objectContaining({
        method: "PUT",
        body: JSON.stringify({ flight_type: "reconnaissance" }),
        headers: { "Content-Type": "application/json", Authorization: "Bearer test-token" },
      })
    );
    expect(result).toEqual({ error: null, runId: "run-3", status: "pending" });
  });

  it("refuses anything but the two types without calling the backend", async () => {
    const fd = new FormData();
    fd.set("flight_type", "spraying");
    const result = await setFlightType("flight-1", { error: null, runId: null, status: null }, fd);
    expect(result.error).toMatch(/application or reconnaissance/);
    expect(fetch).not.toHaveBeenCalled();
  });
});
