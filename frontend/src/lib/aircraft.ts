import { formatDuration, formatLitres } from "@/lib/flightFigures";
import type { JobAircraft, JobAircraftOverview, JobFlightSummary } from "@/lib/types";

// Jobs flown with several drones (docs/adr/0018-multi-aircraft-jobs.md).
// The serial identifies an aircraft; the operator's nickname is what they
// call it, so that is the label when there is one.

export function aircraftLabel(aircraft: JobAircraft): string {
  return aircraft.nicknames[0] ?? aircraft.model ?? aircraft.identifier;
}

export function aircraftDetail(aircraft: JobAircraft): string {
  const make = [aircraft.manufacturer, aircraft.model].filter(Boolean).join(" ");
  return [make || null, `serial ${aircraft.identifier}`].filter(Boolean).join(" · ");
}

// The flight table's aircraft cell: which drone, then what it is.
export function flightAircraftLabel(flight: JobFlightSummary): string {
  const make = [flight.aircraft_manufacturer, flight.aircraft_model].filter(Boolean).join(" ");
  if (flight.aircraft_nickname) return make ? `${flight.aircraft_nickname} (${make})` : flight.aircraft_nickname;
  return make || "Unknown aircraft";
}

function withUnknown(value: string | null, unknown: number, what: string): string | null {
  if (value === null) return unknown > 0 ? `${what} unknown` : null;
  return unknown > 0 ? `${value} (${unknown} without ${what})` : value;
}

// Figures per aircraft. A sum over some flights says how many it misses;
// no figure at all is "unknown", never 0 (ARCHITECTURE §2.3).
export function aircraftFigures(aircraft: JobAircraft): string[] {
  const area =
    aircraft.covered_area_m2 === null ? null : `${(aircraft.covered_area_m2 / 10_000).toFixed(2)} ha flown`;
  const parts = [
    withUnknown(formatDuration(aircraft.duration_seconds), aircraft.duration_unknown_flight_count, "duration"),
    aircraft.application_flight_count > 0
      ? withUnknown(formatLitres(aircraft.application_volume_liters), aircraft.volume_unknown_flight_count, "volume")
      : null,
    aircraft.application_flight_count > 0 ? withUnknown(area, aircraft.area_unknown_flight_count, "area") : null,
  ];
  return parts.filter((p): p is string => p !== null);
}

export function describeFlightCount(aircraft: JobAircraft): string {
  const total = aircraft.flight_ids.length;
  const text = `${total} flight${total === 1 ? "" : "s"}`;
  return aircraft.reconnaissance_flight_count > 0
    ? `${text} (${aircraft.reconnaissance_flight_count} reconnaissance)`
    : text;
}

// Shown only when it adds something to the flight list: more than one
// aircraft, or flights that could not be assigned to one.
export function showAircraftSection(overview: JobAircraftOverview): boolean {
  return (
    overview.aircraft.length > 1 ||
    (overview.aircraft.length > 0 && overview.unidentified_flight_ids.length > 0)
  );
}

export function concurrentPilots(overview: JobAircraftOverview): string[] {
  const names = overview.concurrent_flights
    .map((p) => p.shared_pilot_name)
    .filter((n): n is string => n !== null);
  return [...new Set(names)];
}

// What each signal means and what to check. The platform signals; it never
// says whether an operation was allowed (SECURITY §21).
export function describeAircraftSignals(overview: JobAircraftOverview): string[] {
  const notes: string[] = [];
  for (const signal of overview.signals) {
    if (signal === "same_pilot_concurrent_aircraft") {
      const pilots = concurrentPilots(overview).join(", ");
      notes.push(
        `${pilots} is listed as pilot on flights of different aircraft that overlap in time. ` +
          "Check that your operational authorisation covers one remote pilot flying several aircraft at once."
      );
    } else if (signal === "unidentified_aircraft") {
      const n = overview.unidentified_flight_ids.length;
      notes.push(
        `${n} flight${n === 1 ? " has" : "s have"} no aircraft serial in the file, so ${
          n === 1 ? "it is" : "they are"
        } not assigned to an aircraft.`
      );
    } else if (signal === "concurrency_partly_unknown") {
      notes.push(
        "Some flights have no usable start time or duration, so not every overlap between aircraft can be checked."
      );
    }
  }
  return notes;
}

export function overlapRestsOnUnconfirmedTime(overview: JobAircraftOverview): boolean {
  return overview.concurrent_flights.some((p) => p.time_basis !== "recorded");
}
