import type { IntakeSummary } from "./types";

// Where on the job page each open completion point is dealt with.
export const OPEN_POINT_ANCHOR: Record<string, string> = {
  flights: "flights",
  application_record: "application-records",
  documents: "documents",
  compliance: "compliance",
  observations: "observations",
  report: "reports",
  quote: "commercial",
  invoice: "commercial",
  area_difference: "commercial",
};

export function headline(summary: IntakeSummary): string {
  const total = summary.files.length;
  const busy = summary.files.filter((f) => f.status === "pending" || f.status === "running").length;
  if (!summary.done) return `Reading ${total - busy} of ${total} file${total === 1 ? "" : "s"}…`;
  const n = summary.flights.count;
  if (n === 0) return total === 0 ? "No files in this upload" : "No flights could be read";
  return `${n} flight${n === 1 ? "" : "s"} read`;
}

export function dayRange(first: string | null, last: string | null, format: (d: string) => string): string | null {
  if (!first || !last) return null;
  return first === last ? format(first) : `${format(first)} – ${format(last)}`;
}

export function formatLiters(value: number): string {
  return `${value.toLocaleString("en-GB", { maximumFractionDigits: 1 })} l`;
}
