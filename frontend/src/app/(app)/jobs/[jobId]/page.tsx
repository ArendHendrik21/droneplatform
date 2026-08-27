import Link from "next/link";
import { notFound } from "next/navigation";
import { backendFetch, BackendError } from "@/lib/backend";
import type { Job, JobFlightSourceSummary } from "@/lib/types";
import UploadForm from "./UploadForm";
import ProcessingStatusBadge from "@/components/ProcessingStatusBadge";

export default async function JobDetailPage({
  params,
}: {
  params: Promise<{ jobId: string }>;
}) {
  const { jobId } = await params;

  let job: Job;
  try {
    job = await backendFetch<Job>(`/api/v1/jobs/${jobId}`);
  } catch (error) {
    if (error instanceof BackendError && error.status === 404) {
      notFound();
    }
    throw error;
  }

  const flightSources = await backendFetch<JobFlightSourceSummary[]>(
    `/api/v1/jobs/${jobId}/flight-sources`
  );

  return (
    <div className="space-y-8">
      <div>
        <Link href="/jobs" className="text-sm text-gray-500 hover:text-gray-700">
          &larr; Jobs
        </Link>
        <h1 className="mt-1 text-lg font-semibold text-gray-900">{job.reference}</h1>
        <p className="text-sm text-gray-500">Status: {job.status}</p>
      </div>

      <section>
        <h2 className="text-sm font-semibold text-gray-900">Upload flight source</h2>
        <p className="mt-1 text-sm text-gray-500">
          DJI or XAG KML/KMZ (FLIGHT_DATA_SPEC.md §2). Processing happens in the background -
          the page below updates automatically.
        </p>
        <div className="mt-3">
          <UploadForm jobId={jobId} />
        </div>
      </section>

      <section>
        <h2 className="text-sm font-semibold text-gray-900">Flight sources</h2>
        {flightSources.length === 0 ? (
          <p className="mt-2 text-sm text-gray-500">No flights uploaded yet.</p>
        ) : (
          <ul className="mt-3 divide-y divide-gray-200 rounded-md border border-gray-200 bg-white">
            {flightSources.map((fs) => (
              <li key={fs.source_file_id} className="flex items-center justify-between px-4 py-3">
                <div>
                  <p className="text-sm font-medium text-gray-900">{fs.original_filename}</p>
                  <p className="text-xs text-gray-500">{fs.source_format}</p>
                </div>
                <div className="flex items-center gap-3">
                  {fs.latest_processing_run_id && (
                    <ProcessingStatusBadge
                      runId={fs.latest_processing_run_id}
                      initialStatus={fs.latest_processing_run_status}
                    />
                  )}
                  {fs.flight_id && (
                    <Link
                      href={`/flights/${fs.flight_id}`}
                      className="text-sm font-medium text-blue-700 hover:text-blue-900"
                    >
                      View flight &rarr;
                    </Link>
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
