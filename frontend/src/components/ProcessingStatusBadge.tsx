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
      ? "text-green-700 bg-green-50"
      : run.status === "failed"
        ? "text-red-700 bg-red-50"
        : "text-blue-700 bg-blue-50";

  return (
    <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${color}`}>
      {run.stage ?? run.status}
    </span>
  );
}
