import { describe, expect, it, vi, beforeEach } from "vitest";

vi.mock("next/cache", () => ({ revalidatePath: vi.fn() }));
const redirectMock = vi.fn((url: string) => {
  throw new Error(`NEXT_REDIRECT:${url}`);
});
vi.mock("next/navigation", () => ({ redirect: redirectMock }));

// backend.ts has `import "server-only"`, which throws outside a real Next.js
// server-component render - mock the module entirely rather than letting it
// load (same convention as lib/jobFlights.test.ts).
const backendFetchMock = vi.fn();
vi.mock("@/lib/backend", () => ({ backendFetch: (...args: unknown[]) => backendFetchMock(...args) }));

const { createCustomer } = await import("./actions");

function formDataWith(fields: Record<string, string>): FormData {
  const fd = new FormData();
  for (const [key, value] of Object.entries(fields)) fd.set(key, value);
  return fd;
}

describe("createCustomer", () => {
  beforeEach(() => {
    backendFetchMock.mockReset();
    redirectMock.mockClear();
  });

  it("rejects a blank name without calling the backend", async () => {
    await expect(createCustomer(formDataWith({ name: "  " }))).rejects.toThrow(/name is required/i);
    expect(backendFetchMock).not.toHaveBeenCalled();
  });

  it("posts name/contact fields and redirects to the new customer", async () => {
    backendFetchMock.mockResolvedValue({ id: "cust-1", name: "Van Dijk" });

    await expect(
      createCustomer(formDataWith({ name: "Van Dijk", contact_email: "a@b.com" }))
    ).rejects.toThrow("NEXT_REDIRECT:/customers/cust-1");

    expect(backendFetchMock).toHaveBeenCalledWith(
      "/api/v1/customers",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ name: "Van Dijk", contact_email: "a@b.com", contact_phone: null }),
      })
    );
  });
});
