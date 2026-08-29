import Link from "next/link";
import { notFound } from "next/navigation";
import { backendFetch, BackendError } from "@/lib/backend";
import { listJobFlights } from "@/lib/jobFlights";
import type { FlightSourceLink, JobFlightSummary } from "@/lib/types";
import AttachRowForm, { type FlightOption } from "./AttachRowForm";

function describeFlight(flight: JobFlightSummary): string {
  const aircraft = [flight.aircraft_manufacturer, flight.aircraft_model].filter(Boolean).join(" ");
  const when = flight.started_at ? new Date(flight.started_at).toLocaleString() : "date unknown";
  return `${aircraft || "Unknown aircraft"} - ${when}`;
}

// An enrichment file (e.g. an Excel report) can describe several flights,
// one per row - most resolve automatically (ADR 0002), but some may need an
// operator to say which flight a row belongs to. This page surfaces exactly
// those rows, using only existing endpoints (GET .../rows, POST .../attach).
export default async function ResolveSourceRowsPage({
  params,
}: {
  params: Promise<{ jobId: string; sourceFileId: string }>;
}) {
  const { jobId, sourceFileId } = await params;

  let rows: FlightSourceLink[];
  try {
    rows = await backendFetch<FlightSourceLink[]>(`/api/v1/flights/source-files/${sourceFileId}/rows`);
  } catch (error) {
    if (error instanceof BackendError && error.status === 404) {
      notFound();
    }
    throw error;
  }

  const { flights } = await listJobFlights(jobId);
  const flightById = new Map(flights.map((f) => [f.id, f]));
  const allOptions: FlightOption[] = flights.map((f) => ({ id: f.id, label: describeFlight(f) }));

  const enrichmentRows = rows.filter((r) => r.role === "enrichment");
  const needsReview = enrichmentRows.filter((r) => r.match_status !== "matched");
  const resolved = enrichmentRows.filter((r) => r.match_status === "matched");

  return (
    <div className="space-y-8">
      <div>
        <Link href={`/jobs/${jobId}`} className="text-sm text-gray-500 hover:text-gray-700">
          &larr; Job
        </Link>
        <h1 className="mt-1 text-lg font-semibold text-gray-900">Review uploaded flight details</h1>
        <p className="mt-1 text-sm text-gray-500">
          This file adds detail (like pilot or task information) to existing flights. Some rows could
          not be matched automatically and need your input.
        </p>
      </div>

      <section>
        <h2 className="text-sm font-semibold text-gray-900">Needs your input ({needsReview.length})</h2>
        {needsReview.length === 0 ? (
          <p className="mt-2 text-sm text-gray-500">Nothing needs review - every row matched automatically.</p>
        ) : (
          <ul className="mt-3 space-y-4">
            {needsReview.map((row) => {
              const candidateOptions =
                row.match_status === "ambiguous" && row.match_candidate_flight_ids
                  ? row.match_candidate_flight_ids
                      .map((id) => flightById.get(id))
                      .filter((f): f is JobFlightSummary => Boolean(f))
                      .map((f) => ({ id: f.id, label: describeFlight(f) }))
                  : allOptions;

              return (
                <li key={row.id} className="rounded-md border border-amber-300 bg-amber-50 p-4">
                  <p className="text-sm font-medium text-amber-900">
                    {row.match_status === "ambiguous"
                      ? "Matches more than one flight - choose the right one"
                      : "No matching flight found - choose one manually"}
                  </p>
                  {row.raw_row_data && (
                    <dl className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1 text-xs text-amber-800 sm:grid-cols-3">
                      {Object.entries(row.raw_row_data).map(([key, value]) => (
                        <div key={key}>
                          <dt className="font-medium">{key}</dt>
                          <dd>{value}</dd>
                        </div>
                      ))}
                    </dl>
                  )}
                  <div className="mt-3">
                    <AttachRowForm
                      jobId={jobId}
                      sourceFileId={sourceFileId}
                      rowIndex={row.source_row_index}
                      options={candidateOptions}
                    />
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </section>

      {resolved.length > 0 && (
        <section>
          <h2 className="text-sm font-semibold text-gray-900">Already matched ({resolved.length})</h2>
          <ul className="mt-3 divide-y divide-gray-200 rounded-md border border-gray-200 bg-white">
            {resolved.map((row) => {
              const flight = row.flight_id ? flightById.get(row.flight_id) : undefined;
              return (
                <li key={row.id} className="flex items-center justify-between px-4 py-3 text-sm">
                  <span className="text-gray-700">Row {row.source_row_index + 1}</span>
                  {flight ? (
                    <Link href={`/flights/${flight.id}`} className="text-blue-700 hover:text-blue-900">
                      {describeFlight(flight)} &rarr;
                    </Link>
                  ) : (
                    <span className="text-gray-500">Matched</span>
                  )}
                </li>
              );
            })}
          </ul>
        </section>
      )}
    </div>
  );
}
