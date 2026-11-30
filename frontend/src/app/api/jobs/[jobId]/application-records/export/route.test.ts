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

describe("GET /api/jobs/[jobId]/application-records/export", () => {
  // One test for all paths: next/server under jsdom leaves a stray artifact
  // that misattributes to the next test in the file (same note as the
  // flight export route test).
  it("passes CSV and JSON through, chooses the format from the query, and proxies errors", async () => {
    backendFetchRawMock.mockResolvedValueOnce(new Response("record_id,product_name\nrec-1,X\n"));
    const csv = await GET(new Request("http://test/api/jobs/job-1/application-records/export?format=csv"), {
      params: Promise.resolve({ jobId: "job-1" }),
    });
    expect(backendFetchRawMock).toHaveBeenLastCalledWith(
      "/api/v1/jobs/job-1/application-records/export?format=csv"
    );
    expect(csv.headers.get("Content-Type")).toContain("text/csv");
    expect(csv.headers.get("Content-Disposition")).toContain("application-records-job-1.csv");
    expect(await csv.text()).toBe("record_id,product_name\nrec-1,X\n");

    backendFetchRawMock.mockResolvedValueOnce(new Response('{"records":[]}'));
    const json = await GET(new Request("http://test/api/jobs/job-1/application-records/export?format=xml"), {
      params: Promise.resolve({ jobId: "job-1" }),
    });
    expect(backendFetchRawMock).toHaveBeenLastCalledWith(
      "/api/v1/jobs/job-1/application-records/export?format=json"
    );
    expect(json.headers.get("Content-Type")).toBe("application/json");

    backendFetchRawMock.mockImplementationOnce(async () => {
      throw new FakeBackendError(404, { detail: "Job not found" });
    });
    const missing = await GET(new Request("http://test/x"), { params: Promise.resolve({ jobId: "nope" }) });
    expect(missing.status).toBe(404);
    expect(await missing.json()).toEqual({ detail: "Job not found" });
  });
});
