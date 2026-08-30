import { describe, expect, it, vi, beforeEach } from "vitest";

vi.mock("next/cache", () => ({ revalidatePath: vi.fn() }));
const redirectMock = vi.fn((url: string) => {
  throw new Error(`NEXT_REDIRECT:${url}`);
});
vi.mock("next/navigation", () => ({ redirect: redirectMock }));

const backendFetchMock = vi.fn();
vi.mock("@/lib/backend", () => ({ backendFetch: (...args: unknown[]) => backendFetchMock(...args) }));

const { createProperty } = await import("./actions");

describe("createProperty", () => {
  beforeEach(() => {
    backendFetchMock.mockReset();
    redirectMock.mockClear();
  });

  it("rejects a blank name without calling the backend", async () => {
    const fd = new FormData();
    fd.set("name", "  ");
    await expect(createProperty(fd)).rejects.toThrow(/name is required/i);
    expect(backendFetchMock).not.toHaveBeenCalled();
  });

  it("creates the property and redirects to its detail page", async () => {
    backendFetchMock.mockResolvedValue({ id: "prop-1", name: "Field 12" });
    const fd = new FormData();
    fd.set("name", "Field 12");

    await expect(createProperty(fd)).rejects.toThrow("NEXT_REDIRECT:/properties/prop-1");
    expect(backendFetchMock).toHaveBeenCalledWith(
      "/api/v1/properties",
      expect.objectContaining({ method: "POST", body: JSON.stringify({ name: "Field 12" }) })
    );
  });
});
