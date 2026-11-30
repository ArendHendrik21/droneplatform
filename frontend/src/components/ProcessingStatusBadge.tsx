"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import type { ProcessingRun } from "@/lib/types";

const TERMINAL_STATUSES = new Set(["succeeded", "failed"]);
const POLL_INTERVAL_MS = 3000;

export default function ProcessingStatusBadge({
  runId,
  initialStatus,
}: {
  runId: string;
  initialStatus: string | null;
}) {
  const [run, setRun] = useState<Pick<ProcessingRun, "status" | "stage"> | null>(
    initialStatus ? { status: initialStatus as ProcessingRun["status"], stage: null } : null
  );
  const router = useRouter();

  useEffect(() => {
    if (!run || TERMINAL_STATUSES.has(run.status)) {
      return;
    }
    const timer = setInterval(async () => {
      const res = await fetch(`/api/processing-runs/${runId}`, { cache: "no-store" });
      if (!res.ok) return;
      const updated: ProcessingRun = await res.json();
      setRun(updated);
      if (TERMINAL_STATUSES.has(updated.status)) {
        router.refresh();
      }
    }, POLL_INTERVAL_MS);
    return () => clearInterval(timer);
  }, [run, runId, router]);

  if (!run) return null;

  const color =
    run.status === "succeeded"
      ? "text-muted"
      : run.status === "failed"
        ? "text-danger"
        : "text-warn";

  return (
    <span className={`text-xs ${color}`}>
      {run.stage ?? run.status}
    </span>
  );
}
