"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import type { ReprocessState } from "./actions";

const TERMINAL_STATUSES = new Set(["succeeded", "failed"]);
const POLL_INTERVAL_MS = 3000;

export type TrackedRun = { id: string; status: string } | null;

function runFromState(state: ReprocessState): TrackedRun {
  return state.runId ? { id: state.runId, status: state.status ?? "pending" } : null;
}

// Tracks the ProcessingRun an action started: polls it until it is terminal,
// then refreshes the page so the new flight values show. Shared by
// ReprocessControl and FlightTypeControl.
//
// Polling updates `run.status` independently of `state` (which only
// changes on a new form submission), so it can't be plain derived state -
// but it must still reset whenever a *new* action result comes in. React's
// documented pattern for this is adjusting state during render (comparing
// against the previous render's `state`), not an effect that calls
// setState on every `state` change.
export function useProcessingRun(state: ReprocessState): { run: TrackedRun; isActive: boolean } {
  const router = useRouter();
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

  return { run, isActive: Boolean(run && !TERMINAL_STATUSES.has(run.status)) };
}
