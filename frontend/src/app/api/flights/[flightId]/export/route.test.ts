import { describe, expect, it, vi } from "vitest";

const { backendFetchMock, FakeBackendError } = vi.hoisted(() => {
  class FakeBackendError extends Error {
    status: number;
    body: unknown;
    constructor(status: number, body: unknown) {
      super("backend error");
      this.status = status;
      this.body = body;
    }
  }
  return { backendFetchMock: vi.fn(), FakeBackendError };
});

vi.mock("@/lib/backend", () => ({
  backendFetch: backendFetchMock,
  BackendError: FakeBackendError,
}));

const { GET } = await import("./route");

describe("GET /api/flights/[flightId]/export", () => {
  // SECURITY.md §22 / ADR 0002 decision 5: pilot_name is internal-only and
  // must never reach the customer-facing export. The backend already omits
  // it from GET /flights/{id}/export entirely (not just nulled) - this
  // proves the frontend proxy is a pure pass-through that can't reintroduce
  // it, unlike the internal flight page which deliberately does render it.
  //
  // Both scenarios are asserted in one test (rather than two `it` blocks) -
  // next/server's NextResponse leaves a stray unhandled-rejection-shaped
  // artifact under jsdom+vitest that otherwise misattributes to whichever
  // test runs next in the same file; a test-environment quirk, not a
  // behavior of the route itself (each path was verified correct in isolation).
  it("passes the export payload through unchanged and proxies backend errors without leaking internal detail", async () => {
    const backendPayload = {
      flight_id: "flight-1",
      aircraft: { manufacturer: "DJI", model: "T40" },
      timing: { started_at: null, ended_at: null, duration: { available: false, value: null, unit: null } },
    };
    backendFetchMock.mockResolvedValue(backendPayload);

    const okResponse = await GET(new Request("http://test"), {
      params: Promise.resolve({ flightId: "flight-1" }),
    });
    const okBody = await okResponse.json();
    expect(okBody).toEqual(backendPayload);
    expect(JSON.stringify(okBody)).not.toContain("pilot");

    backendFetchMock.mockImplementation(async () => {
      throw new FakeBackendError(404, { detail: "Flight not found" });
    });

    const errorResponse = await GET(new Request("http://test"), {
      params: Promise.resolve({ flightId: "missing" }),
    });
    expect(errorResponse.status).toBe(404);
    expect(await errorResponse.json()).toEqual({ detail: "Flight not found" });
  });
});
