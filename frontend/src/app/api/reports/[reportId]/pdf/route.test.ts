import { describe, expect, it, vi } from "vitest";

const { backendFetchRawMock, FakeBackendError } = vi.hoisted(() => {
  class FakeBackendError extends Error {
    status: number;
    body: unknown;
    constructor(status: number, body: unknown) {
      super("backend error");
      this.status = status;
      this.body = body;
    }
  }
  return { backendFetchRawMock: vi.fn(), FakeBackendError };
});

vi.mock("@/lib/backend", () => ({
  backendFetchRaw: backendFetchRawMock,
  BackendError: FakeBackendError,
}));

const { GET } = await import("./route");

describe("GET /api/reports/[reportId]/pdf", () => {
  // One test for all paths (see the application-record export route test).
  it("passes the PDF bytes, name and checksum through, and proxies errors", async () => {
    const bytes = new Uint8Array([0x25, 0x50, 0x44, 0x46]);
    backendFetchRawMock.mockResolvedValueOnce(
      new Response(bytes, {
        headers: {
          "Content-Disposition": 'attachment; filename="behandelrapport-2026-041-v1.pdf"',
          "X-Content-SHA256": "abc123",
        },
      })
    );
    const ok = await GET(new Request("http://test/api/reports/rep-1/pdf"), {
      params: Promise.resolve({ reportId: "rep-1" }),
    });
    expect(backendFetchRawMock).toHaveBeenLastCalledWith("/api/v1/reports/rep-1/pdf");
    expect(ok.headers.get("Content-Type")).toBe("application/pdf");
    expect(ok.headers.get("Content-Disposition")).toContain("behandelrapport-2026-041-v1.pdf");
    expect(ok.headers.get("X-Content-SHA256")).toBe("abc123");
    expect(new Uint8Array(await ok.arrayBuffer())).toEqual(bytes);

    backendFetchRawMock.mockImplementationOnce(async () => {
      throw new FakeBackendError(409, { detail: "Report is not ready" });
    });
    const notReady = await GET(new Request("http://test/x"), { params: Promise.resolve({ reportId: "rep-2" }) });
    expect(notReady.status).toBe(409);
    expect(await notReady.json()).toEqual({ detail: "Report is not ready" });
  });
});
