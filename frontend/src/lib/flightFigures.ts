import type { JobFlightSummary } from "@/lib/types";

// One-line figures per flight for the job page, and the job's totals.
// Areas per flight are calculated and may overlap between flights; the
// job's area within the parcel is the Parcel coverage section's figure.

export function formatDuration(seconds: number | null): string | null {
  if (seconds === null) return null;
  const minutes = seconds / 60;
  return minutes < 60 ? `${minutes.toFixed(1)} min` : `${Math.floor(minutes / 60)} h ${Math.round(minutes % 60)} min`;
}

export function formatLitres(litres: number | null): string | null {
  return litres === null ? null : `${litres.toFixed(1)} L`;
}

export function flightFigures(flight: JobFlightSummary): string[] {
  const parts = [
    formatDuration(flight.duration_seconds),
    formatLitres(flight.application_volume_liters),
    flight.covered_area_m2 === null ? null : `${(flight.covered_area_m2 / 10_000).toFixed(2)} ha flown`,
  ];
  return parts.filter((p): p is string => p !== null);
}

// "2025-10-01T05:34:22" -> "2025-10-01 05:34 (from file name, time zone unconfirmed)"
export function describeFlightTime(flight: JobFlightSummary): string {
  if (flight.started_at) return new Date(flight.started_at).toLocaleString();
  if (flight.filename_timestamp) {
    return `${flight.filename_timestamp.slice(0, 16).replace("T", " ")} (from file name, time zone unconfirmed)`;
  }
  return "Date unknown";
}

// For lists of flights: the time without the repeated caveat; the caller
// shows the caveat once ("* from file name, time zone unconfirmed").
export function flightTimeLabel(flight: JobFlightSummary): { text: string; fromFileName: boolean } {
  if (flight.started_at) return { text: new Date(flight.started_at).toLocaleString(), fromFileName: false };
  if (flight.filename_timestamp) {
    return { text: `${flight.filename_timestamp.slice(0, 16).replace("T", " ")} *`, fromFileName: true };
  }
  return { text: "Date unknown", fromFileName: false };
}

export interface JobFlightTotals {
  flightCount: number;
  durationSeconds: number | null;
  litres: number | null;
  // How many flights lack a figure - a total over some flights is labelled.
  missingDuration: number;
  missingLitres: number;
}

export function jobFlightTotals(flights: JobFlightSummary[]): JobFlightTotals {
  const sum = (values: (number | null)[]) => {
    const present = values.filter((v): v is number => v !== null);
    return present.length === 0 ? null : present.reduce((a, b) => a + b, 0);
  };
  return {
    flightCount: flights.length,
    durationSeconds: sum(flights.map((f) => f.duration_seconds)),
    litres: sum(flights.map((f) => f.application_volume_liters)),
    missingDuration: flights.filter((f) => f.duration_seconds === null).length,
    missingLitres: flights.filter((f) => f.application_volume_liters === null).length,
  };
}

export function describeTotals(totals: JobFlightTotals): string {
  const parts = [`${totals.flightCount} flight${totals.flightCount === 1 ? "" : "s"}`];
  const duration = formatDuration(totals.durationSeconds);
  if (duration) {
    parts.push(totals.missingDuration ? `${duration} (${totals.missingDuration} without duration)` : duration);
  }
  const litres = formatLitres(totals.litres);
  if (litres) {
    parts.push(totals.missingLitres ? `${litres} (${totals.missingLitres} without volume)` : litres);
  }
  return parts.join(" · ");
}
