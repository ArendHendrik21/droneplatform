import { afterEach, describe, expect, it, vi } from "vitest";

const { GET } = await import("./route");

describe("GET /r/[token] (public share link)", () => {
  afterEach(() => vi.unstubAllGlobals());

  // One test for all paths (see the application-record export route test).
  it("serves the PDF inline, and explains expired and unknown links in Dutch", async () => {
    process.env.BACKEND_API_URL = "http://backend";
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);

    fetchMock.mockResolvedValueOnce(
      new Response(new Uint8Array([0x25, 0x50, 0x44, 0x46]), {
        headers: { "Content-Disposition": 'inline; filename="behandelrapport-x-v1.pdf"' },
      })
    );
    const ok = await GET(new Request("http://test/r/abc"), { params: Promise.resolve({ token: "abc" }) });
    expect(fetchMock).toHaveBeenLastCalledWith("http://backend/api/v1/public/report-links/abc", {
      cache: "no-store",
    });
    expect(ok.headers.get("Content-Type")).toBe("application/pdf");
    expect(ok.headers.get("Content-Disposition")).toContain("inline");
    expect(ok.headers.get("X-Robots-Tag")).toContain("noindex");

    fetchMock.mockResolvedValueOnce(new Response("{}", { status: 410 }));
    const gone = await GET(new Request("http://test/r/old"), { params: Promise.resolve({ token: "old" }) });
    expect(gone.status).toBe(410);
    expect(await gone.text()).toContain("verlopen of ingetrokken");

    fetchMock.mockResolvedValueOnce(new Response("{}", { status: 404 }));
    const missing = await GET(new Request("http://test/r/x"), { params: Promise.resolve({ token: "x" }) });
    expect(missing.status).toBe(404);
    expect(await missing.text()).toContain("Link niet gevonden");
  });
});
