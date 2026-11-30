"use client";

import { useState } from "react";
import {
  UNITS,
  VAT_RATES,
  displayQuantity,
  formatEuro,
  parseEuro,
  previewTotals,
  storedQuantity,
} from "@/lib/commercial";
import type { LineItem, LineUnit } from "@/lib/types";

interface Row {
  description: string;
  unit: LineUnit;
  quantity: string; // as typed: ha for area
  price: string; // as typed, euros
  vat_rate: string;
  // The stored quantity this row was loaded with, kept exactly while the
  // shown value is not edited (ha are shown rounded; m2 are stored).
  stored?: { unit: LineUnit; shown: string; quantity: string };
}

function toRow(line: LineItem): Row {
  return {
    description: line.description,
    unit: line.unit,
    stored: { unit: line.unit, shown: displayQuantity(line), quantity: line.quantity },
    quantity: displayQuantity(line),
    price: (line.unit_price_cents / 100).toFixed(2).replace(".", ","),
    vat_rate: line.vat_rate,
  };
}

const EMPTY_ROW: Row = { description: "", unit: "area", quantity: "", price: "", vat_rate: "21" };

// Rows that are complete become line items; the rest are reported back.
export function rowsToLines(rows: Row[]): { lines: LineItem[]; incomplete: number } {
  const lines: LineItem[] = [];
  let incomplete = 0;
  for (const row of rows) {
    if (!row.description.trim() && !row.quantity.trim() && !row.price.trim()) continue;
    const unchanged = row.stored && row.stored.unit === row.unit && row.stored.shown === row.quantity;
    const quantity = unchanged ? row.stored!.quantity : storedQuantity(row.unit, row.quantity);
    const price = parseEuro(row.price);
    if (!row.description.trim() || quantity === null || price === null) {
      incomplete += 1;
      continue;
    }
    lines.push({
      description: row.description.trim(),
      unit: row.unit,
      quantity,
      unit_price_cents: price,
      vat_rate: row.vat_rate,
    });
  }
  return { lines, incomplete };
}

// The line items of a draft quote or invoice. The form posts them as JSON
// in "lines_json"; the backend validates and recalculates the totals.
export default function LinesEditor({ initial }: { initial: LineItem[] }) {
  const [rows, setRows] = useState<Row[]>(initial.length > 0 ? initial.map(toRow) : [{ ...EMPTY_ROW }]);
  const { lines, incomplete } = rowsToLines(rows);
  const totals = previewTotals(lines);

  function update(index: number, change: Partial<Row>) {
    setRows(rows.map((row, i) => (i === index ? { ...row, ...change } : row)));
  }

  return (
    <div className="space-y-2">
      <input type="hidden" name="lines_json" value={JSON.stringify(lines)} />
      <table className="numbers w-full text-left text-sm">
        <thead className="border-b border-rule text-xs text-muted">
          <tr>
            <th className="py-1.5 pr-2 font-normal">Description</th>
            <th className="w-24 py-1.5 pr-2 font-normal">Quantity</th>
            <th className="w-24 py-1.5 pr-2 font-normal">Unit</th>
            <th className="w-28 py-1.5 pr-2 font-normal">Price per unit</th>
            <th className="w-20 py-1.5 pr-2 font-normal">VAT</th>
            <th className="w-8" />
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr key={index}>
              <td className="py-1 pr-2">
                <input
                  aria-label="Description"
                  value={row.description}
                  onChange={(e) => update(index, { description: e.target.value })}
                  className="field w-full"
                />
              </td>
              <td className="py-1 pr-2">
                <input
                  aria-label="Quantity"
                  inputMode="decimal"
                  value={row.quantity}
                  onChange={(e) => update(index, { quantity: e.target.value })}
                  className="field w-full text-right"
                />
              </td>
              <td className="py-1 pr-2">
                <select
                  aria-label="Unit"
                  value={row.unit}
                  onChange={(e) => update(index, { unit: e.target.value as LineUnit })}
                  className="field w-full"
                >
                  {UNITS.map((u) => (
                    <option key={u.value} value={u.value}>
                      {u.label}
                    </option>
                  ))}
                </select>
              </td>
              <td className="py-1 pr-2">
                <input
                  aria-label="Price per unit"
                  inputMode="decimal"
                  placeholder="0,00"
                  value={row.price}
                  onChange={(e) => update(index, { price: e.target.value })}
                  className="field w-full text-right"
                />
              </td>
              <td className="py-1 pr-2">
                <select
                  aria-label="VAT"
                  value={row.vat_rate}
                  onChange={(e) => update(index, { vat_rate: e.target.value })}
                  className="field w-full"
                >
                  {VAT_RATES.map((rate) => (
                    <option key={rate} value={rate}>
                      {rate}%
                    </option>
                  ))}
                </select>
              </td>
              <td className="py-1 text-right">
                <button
                  type="button"
                  aria-label="Remove line"
                  onClick={() => setRows(rows.filter((_, i) => i !== index))}
                  className="text-sm text-muted hover:text-ink"
                >
                  ×
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="flex items-baseline justify-between">
        <button type="button" className="text-action" onClick={() => setRows([...rows, { ...EMPTY_ROW }])}>
          Add line
        </button>
        <p className="numbers text-sm text-muted">
          {formatEuro(totals.subtotal)} + VAT {formatEuro(totals.vat)} ={" "}
          <span className="font-semibold text-ink">{formatEuro(totals.total)}</span>
        </p>
      </div>
      {incomplete > 0 && (
        <p className="note-warn">
          {incomplete} line{incomplete === 1 ? " is" : "s are"} incomplete and will not be saved.
        </p>
      )}
    </div>
  );
}
