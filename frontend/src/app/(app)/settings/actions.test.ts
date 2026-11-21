import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("next/cache", () => ({ revalidatePath: vi.fn() }));

class FakeBackendError extends Error {
  constructor(public status: number) {
    super(`backend ${status}`);
  }
}
const backendFetchMock = vi.fn();
vi.mock("@/lib/backend", () => ({
  backendFetch: (...args: unknown[]) => backendFetchMock(...args),
  BackendError: FakeBackendError,
}));

const { updateTimeZone } = await import("./actions");

function form(zone: string): FormData {
  const fd = new FormData();
  fd.set("time_zone", zone);
  return fd;
}

describe("updateTimeZone", () => {
  beforeEach(() => {
    backendFetchMock.mockReset();
  });

  it("patches the organization with the chosen zone", async () => {
    backendFetchMock.mockResolvedValue({});
    const state = await updateTimeZone({ error: null, saved: false }, form("Europe/Rome"));
    expect(state).toEqual({ error: null, saved: true });
    expect(backendFetchMock).toHaveBeenCalledWith(
      "/api/v1/organization",
      expect.objectContaining({ method: "PATCH", body: JSON.stringify({ time_zone: "Europe/Rome" }) })
    );
  });

  it("explains a refusal for a role that may not change it", async () => {
    backendFetchMock.mockRejectedValue(new FakeBackendError(403));
    const state = await updateTimeZone({ error: null, saved: false }, form("Europe/Rome"));
    expect(state.error).toMatch(/owner or administrator/);
  });

  it("does not call the backend without a zone", async () => {
    const state = await updateTimeZone({ error: null, saved: false }, form(" "));
    expect(state.error).toMatch(/Choose/);
    expect(backendFetchMock).not.toHaveBeenCalled();
  });
});
