import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import LinesEditor, { rowsToLines } from "./LinesEditor";

describe("LinesEditor", () => {
  it("turns typed hectares and euros into stored lines and skips incomplete rows", () => {
    const { lines, incomplete } = rowsToLines([
      { description: "Bladbemesting", unit: "area", quantity: "15,37", price: "45,00", vat_rate: "21" },
      { description: "Voorrijkosten", unit: "piece", quantity: "1", price: "75", vat_rate: "21" },
      { description: "Half ingevuld", unit: "hour", quantity: "", price: "60", vat_rate: "21" },
      { description: "", unit: "area", quantity: "", price: "", vat_rate: "21" },
    ]);
    expect(lines).toEqual([
      { description: "Bladbemesting", unit: "area", quantity: "153700", unit_price_cents: 4500, vat_rate: "21" },
      { description: "Voorrijkosten", unit: "piece", quantity: "1", unit_price_cents: 7500, vat_rate: "21" },
    ]);
    expect(incomplete).toBe(1);
  });

  it("keeps an untouched stored area exactly, even though it is shown rounded", () => {
    const { lines } = rowsToLines([
      {
        description: "Behandeling",
        unit: "area",
        quantity: "15.1784",
        price: "45,00",
        vat_rate: "21",
        stored: { unit: "area", shown: "15.1784", quantity: "151784.123" },
      },
    ]);
    expect(lines[0].quantity).toBe("151784.123");
  });

  it("shows a live total and posts the lines as JSON", () => {
    const { container } = render(
      <LinesEditor
        initial={[{ description: "Bladbemesting", unit: "area", quantity: "100000", unit_price_cents: 4500, vat_rate: "21" }]}
      />
    );
    expect(screen.getByDisplayValue("10")).toBeInTheDocument(); // 100000 m2 shown as 10 ha
    expect(screen.getByText("€ 544,50")).toBeInTheDocument(); // 450 + 94,50 VAT
    fireEvent.click(screen.getByText("Add line"));
    expect(screen.getAllByLabelText("Description")).toHaveLength(2);
    const hidden = container.querySelector('input[name="lines_json"]') as HTMLInputElement;
    expect(JSON.parse(hidden.value)).toHaveLength(1);
  });
});
