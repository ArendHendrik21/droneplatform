import { notFound } from "next/navigation";
import { backendFetch, BackendError } from "@/lib/backend";
import type { IntakeSummary, Job } from "@/lib/types";
import IntakeView from "./IntakeView";

export default async function IntakePage({
  params,
  searchParams,
}: {
  params: Promise<{ jobId: string }>;
  searchParams: Promise<{ since?: string; refused?: string | string[] }>;
}) {
  const { jobId } = await params;
  const { since, refused } = await searchParams;
  if (!since || Number.isNaN(Date.parse(since))) notFound();

  let job: Job;
  let summary: IntakeSummary;
  try {
    [job, summary] = await Promise.all([
      backendFetch<Job>(`/api/v1/jobs/${jobId}`),
      backendFetch<IntakeSummary>(`/api/v1/jobs/${jobId}/intake?since=${encodeURIComponent(since)}`),
    ]);
  } catch (error) {
    if (error instanceof BackendError && error.status === 404) notFound();
    throw error;
  }

  return (
    <IntakeView
      summary={summary}
      jobId={jobId}
      jobReference={job.reference}
      propertyName={job.property_name}
      refused={refused === undefined ? [] : Array.isArray(refused) ? refused : [refused]}
    />
  );
}
