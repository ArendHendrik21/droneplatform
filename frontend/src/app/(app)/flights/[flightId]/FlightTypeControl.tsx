"use client";

import { useActionState } from "react";
import type { FlightType } from "@/lib/types";
import { setFlightType, type ReprocessState } from "./actions";
import { useProcessingRun } from "./useProcessingRun";

const initialState: ReprocessState = { error: null, runId: null, status: null };

// The operator says whether this flight sprayed or only looked
// (FLIGHT_DATA_SPEC.md §7: "otherwise from operator input" - no export seen
// so far says so itself). Applied through a reprocess, so the flight's
// application data, coverage and warnings follow the new type.
export default function FlightTypeControl({
  flightId,
  flightType,
}: {
  flightId: string;
  flightType: FlightType;
}) {
  const [state, formAction, pending] = useActionState(setFlightType.bind(null, flightId), initialState);
  const { run, isActive } = useProcessingRun(state);

  return (
    <form action={formAction} className="flex flex-wrap items-center gap-2 text-sm">
      <label className="text-gray-600" htmlFor={`flight-type-${flightId}`}>
        Flight type
      </label>
      <select
        id={`flight-type-${flightId}`}
        name="flight_type"
        defaultValue={flightType}
        disabled={pending || isActive}
        className="rounded-md border border-gray-300 px-2 py-1 text-sm"
      >
        <option value="application">Application (sprayed or spread)</option>
        <option value="reconnaissance">Reconnaissance (no application)</option>
      </select>
      <button
        type="submit"
        disabled={pending || isActive}
        className="rounded-md border border-gray-300 bg-white px-3 py-1 text-sm font-medium text-gray-700 hover:bg-gray-50 disabled:cursor-not-allowed disabled:opacity-50"
      >
        {isActive ? "Applying..." : pending ? "Saving..." : "Change"}
      </button>
      {run && isActive && <span className="text-xs text-gray-500">Reprocessing the flight log ({run.status})</span>}
      {state.error && <p className="w-full text-sm text-red-600">{state.error}</p>}
    </form>
  );
}
