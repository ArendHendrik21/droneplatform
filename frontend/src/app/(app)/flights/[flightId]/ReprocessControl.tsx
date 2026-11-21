"use client";

import { useActionState } from "react";
import { reprocessFlight, type ReprocessState } from "./actions";
import type { ProcessingRunStatus } from "@/lib/types";
import { useProcessingRun } from "./useProcessingRun";

const initialState: ReprocessState = { error: null, runId: null, status: null };

// Reprocesses a flight's flight log with the current parser (an operator
// action for "something looks off, try again" - e.g. after a parser fix).
// Reuses the same backend endpoint/mechanism the initial upload does; this
// component only tracks and displays the resulting ProcessingRun, exactly
// like ProcessingStatusBadge already does for uploads.
export default function ReprocessControl({
  flightId,
  initialRunId,
  initialStatus,
}: {
  flightId: string;
  initialRunId: string | null;
  initialStatus: ProcessingRunStatus | null;
}) {
  const boundAction = reprocessFlight.bind(null, flightId);
  const [state, formAction, pending] = useActionState(
    boundAction,
    initialRunId ? { error: null, runId: initialRunId, status: initialStatus } : initialState
  );
  const { run, isActive } = useProcessingRun(state);

  return (
    <div className="flex flex-wrap items-center gap-3">
      <form action={formAction}>
        <button
          type="submit"
          disabled={pending || isActive}
          className="rounded-md border border-gray-300 bg-white px-3 py-1.5 text-sm font-medium text-gray-700 hover:bg-gray-50 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {isActive ? "Reprocessing..." : pending ? "Starting..." : "Reprocess flight"}
        </button>
      </form>

      {run && (
        <span
          className={`rounded-full px-2 py-0.5 text-xs font-medium ${
            run.status === "succeeded"
              ? "bg-green-50 text-green-700"
              : run.status === "failed"
                ? "bg-red-50 text-red-700"
                : "bg-blue-50 text-blue-700"
          }`}
        >
          {run.status}
        </span>
      )}

      {state.error && <p className="text-sm text-red-600">{state.error}</p>}
    </div>
  );
}
