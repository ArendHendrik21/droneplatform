import { describe, expect, it } from "vitest";
import { displayQuantity, formatEuro, lineTotalCents, parseEuro, previewTotals, storedQuantity } from "./commercial";
import type { LineItem } from "./types";

const area: LineItem = {
  description: "Bladbemesting",
  unit: "area",
  quantity: "153709",
  unit_price_cents: 4500,
  vat_rate: "21",
};

describe("money and quantities", () => {
  it("formats and parses euros the Dutch way", () => {
    expect(formatEuro(123456)).toBe("€ 1.234,56");
    expect(formatEuro(5)).toBe("€ 0,05");
    expect(parseEuro("45,00")).toBe(4500);
    expect(parseEuro("€ 1.234,50")).toBe(123450);
    expect(parseEuro("45.5")).toBe(4550);
    expect(parseEuro("abc")).toBeNull();
    expect(parseEuro("")).toBeNull();
  });

  it("shows area in hectares and stores it in m2", () => {
    expect(displayQuantity(area)).toBe("15.3709");
    expect(storedQuantity("area", "15,3709")).toBe("153709");
    expect(storedQuantity("piece", "2")).toBe("2");
    expect(storedQuantity("area", "-1")).toBeNull();
  });

  it("previews the same totals as the backend (per line half up, VAT per rate)", () => {
    expect(lineTotalCents(area)).toBe(69169);
    const travel: LineItem = { description: "Voorrijkosten", unit: "piece", quantity: "1", unit_price_cents: 7500, vat_rate: "21" };
    const product: LineItem = { description: "Middel", unit: "volume", quantity: "30", unit_price_cents: 1250, vat_rate: "9" };
    expect(previewTotals([area, travel, product])).toEqual({
      subtotal: 69169 + 7500 + 37500,
      vat: 16100 + 3375,
      total: 69169 + 7500 + 37500 + 16100 + 3375,
    });
  });
});
