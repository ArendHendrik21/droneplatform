import { describe, expect, it, vi, beforeEach } from "vitest";

vi.mock("next/cache", () => ({ revalidatePath: vi.fn() }));

class MockBackendError extends Error {
  constructor(
    public status: number,
    public body: unknown
  ) {
    super(`Backend request failed with status ${status}`);
  }
}
const backendFetchMock = vi.fn();
vi.mock("@/lib/backend", () => ({
  backendFetch: (...args: unknown[]) => backendFetchMock(...args),
  BackendError: MockBackendError,
}));

const { drawBoundary, importBoundaryFromBrp, importBoundaryGeoJson, updateProperty } = await import("./actions");

describe("updateProperty", () => {
  beforeEach(() => {
    backendFetchMock.mockReset();
  });

  it("PATCHes the property name", async () => {
    backendFetchMock.mockResolvedValue({});
    const fd = new FormData();
    fd.set("name", "Renamed field");

    await updateProperty("prop-1", fd);

    expect(backendFetchMock).toHaveBeenCalledWith(
      "/api/v1/properties/prop-1",
      expect.objectContaining({ method: "PATCH", body: JSON.stringify({ name: "Renamed field" }) })
    );
  });

  it("sends the parcel reference, and a blank one as null", async () => {
    backendFetchMock.mockResolvedValue({});
    const fd = new FormData();
    fd.set("name", "Field 12");
    fd.set("parcel_reference", " NL-0123 ");
    await updateProperty("prop-1", fd);
    expect(backendFetchMock).toHaveBeenLastCalledWith(
      "/api/v1/properties/prop-1",
      expect.objectContaining({ body: JSON.stringify({ name: "Field 12", parcel_reference: "NL-0123" }) })
    );

    fd.set("parcel_reference", "  ");
    await updateProperty("prop-1", fd);
    expect(backendFetchMock).toHaveBeenLastCalledWith(
      "/api/v1/properties/prop-1",
      expect.objectContaining({ body: JSON.stringify({ name: "Field 12", parcel_reference: null }) })
    );
  });
});

describe("drawBoundary", () => {
  beforeEach(() => {
    backendFetchMock.mockReset();
  });

  const geometry = { type: "Polygon" as const, coordinates: [[[0, 0], [1, 0], [1, 1], [0, 0]]] };

  it("posts the drawn geometry to the draw endpoint", async () => {
    backendFetchMock.mockResolvedValue({ id: "b-1" });

    const result = await drawBoundary("prop-1", geometry);

    expect(backendFetchMock).toHaveBeenCalledWith(
      "/api/v1/properties/prop-1/boundary/draw",
      expect.objectContaining({ method: "POST", body: JSON.stringify({ geometry }) })
    );
    expect(result).toEqual({});
  });

  it("returns the backend's error detail instead of throwing, for the map UI to show inline", async () => {
    backendFetchMock.mockRejectedValue(
      new MockBackendError(400, { detail: "Boundary geometry is not a valid polygon" })
    );

    const result = await drawBoundary("prop-1", geometry);

    expect(result.error).toBe("Boundary geometry is not a valid polygon");
  });
});

describe("importBoundaryGeoJson", () => {
  beforeEach(() => {
    backendFetchMock.mockReset();
  });

  it("rejects invalid JSON before calling the backend", async () => {
    const fd = new FormData();
    fd.set("geojson", "not json");
    await expect(importBoundaryGeoJson("prop-1", fd)).rejects.toThrow(/not valid json/i);
    expect(backendFetchMock).not.toHaveBeenCalled();
  });

  it("parses and posts valid GeoJSON to the import endpoint", async () => {
    backendFetchMock.mockResolvedValue({ id: "b-1" });
    const fd = new FormData();
    fd.set("geojson", '{"type":"Polygon","coordinates":[[[0,0],[1,0],[1,1],[0,0]]]}');

    await importBoundaryGeoJson("prop-1", fd);

    expect(backendFetchMock).toHaveBeenCalledWith(
      "/api/v1/properties/prop-1/boundary/import",
      expect.objectContaining({ method: "POST" })
    );
  });
});

describe("importBoundaryFromBrp", () => {
  beforeEach(() => {
    backendFetchMock.mockReset();
  });

  it("posts the parsed point", async () => {
    backendFetchMock.mockResolvedValue({ id: "b-2" });
    const fd = new FormData();
    fd.set("coordinates", "52.548, 5.735");
    const state = await importBoundaryFromBrp("prop-1", { error: null, saved: false }, fd);
    expect(state).toEqual({ error: null, saved: true });
    expect(backendFetchMock).toHaveBeenCalledWith(
      "/api/v1/properties/prop-1/boundary/from-brp",
      expect.objectContaining({ body: JSON.stringify({ latitude: 52.548, longitude: 5.735 }) })
    );
  });

  it("explains an unreadable point without calling the backend", async () => {
    const fd = new FormData();
    fd.set("coordinates", "Dronten");
    const state = await importBoundaryFromBrp("prop-1", { error: null, saved: false }, fd);
    expect(state.error).toMatch(/latitude and longitude/);
    expect(backendFetchMock).not.toHaveBeenCalled();
  });
});
