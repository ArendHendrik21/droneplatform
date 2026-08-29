"use client";

import { useActionState, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { reprocessFlight, type ReprocessState } from "./actions";
import type { ProcessingRunStatus } from "@/lib/types";

const TERMINAL_STATUSES = new Set(["succeeded", "failed"]);
const POLL_INTERVAL_MS = 3000;

const initialState: ReprocessState = { error: null, runId: null, status: null };

function runFromState(state: ReprocessState): { id: string; status: string } | null {
  return state.runId ? { id: state.runId, status: state.status ?? "pending" } : null;
}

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
  const router = useRouter();

  // Polling updates `run.status` independently of `state` (which only
  // changes on a new form submission), so it can't be plain derived state -
  // but it must still reset whenever a *new* action result comes in. React's
  // documented pattern for this is adjusting state during render (comparing
  // against the previous render's `state`), not an effect that calls
  // setState on every `state` change.
  const [prevState, setPrevState] = useState(state);
  const [run, setRun] = useState(runFromState(state));
  if (state !== prevState) {
    setPrevState(state);
    setRun(runFromState(state));
  }

  useEffect(() => {
    if (!run || TERMINAL_STATUSES.has(run.status)) return;
    const timer = setInterval(async () => {
      const res = await fetch(`/api/processing-runs/${run.id}`, { cache: "no-store" });
      if (!res.ok) return;
      const updated: { status: string } = await res.json();
      setRun({ id: run.id, status: updated.status });
      if (TERMINAL_STATUSES.has(updated.status)) {
        router.refresh();
      }
    }, POLL_INTERVAL_MS);
    return () => clearInterval(timer);
  }, [run, router]);

  const isActive = Boolean(run && !TERMINAL_STATUSES.has(run.status));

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
