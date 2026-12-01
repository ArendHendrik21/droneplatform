import { describe, expect, it, vi, beforeEach } from "vitest";

vi.mock("next/cache", () => ({ revalidatePath: vi.fn() }));

const backendFetchMock = vi.fn();
vi.mock("@/lib/backend", () => ({ backendFetch: (...args: unknown[]) => backendFetchMock(...args) }));

const { updateCustomer } = await import("./actions");

function formDataWith(fields: Record<string, string>): FormData {
  const fd = new FormData();
  for (const [key, value] of Object.entries(fields)) fd.set(key, value);
  return fd;
}

describe("updateCustomer", () => {
  beforeEach(() => {
    backendFetchMock.mockReset();
  });

  it("PATCHes the customer with all form fields, empty ones as null", async () => {
    backendFetchMock.mockResolvedValue({});

    await updateCustomer("cust-1", formDataWith({ name: "New Name", contact_email: "" }));

    expect(backendFetchMock).toHaveBeenCalledWith(
      "/api/v1/customers/cust-1",
      expect.objectContaining({
        method: "PATCH",
        body: JSON.stringify({
          name: "New Name",
          contact_email: null,
          contact_phone: null,
          billing_address_line: null,
          billing_postal_code: null,
          billing_city: null,
          billing_country_code: null,
          vat_number: null,
          report_language: null,
        }),
      })
    );
  });

  it("sends the chosen report language", async () => {
    backendFetchMock.mockResolvedValue({});
    await updateCustomer("cust-1", formDataWith({ name: "Azienda", report_language: "it" }));
    const body = JSON.parse(backendFetchMock.mock.calls[0][1].body);
    expect(body.report_language).toBe("it");
  });

  it("rejects a blank name", async () => {
    await expect(updateCustomer("cust-1", formDataWith({ name: "" }))).rejects.toThrow(
      /name is required/i
    );
    expect(backendFetchMock).not.toHaveBeenCalled();
  });
});
