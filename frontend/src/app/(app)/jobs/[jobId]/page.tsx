import Link from "next/link";
import { notFound } from "next/navigation";
import { backendFetch, BackendError } from "@/lib/backend";
import { listJobFlights } from "@/lib/jobFlights";
import { describeFlightType } from "@/lib/sourceLabels";
import { describeFlightTime, describeTotals, flightFigures, jobFlightTotals } from "@/lib/flightFigures";
import type {
  ApplicationRecord,
  Customer,
  CustomerReportSummary,
  Job,
  Organization,
  ParcelCoverage,
  Property,
} from "@/lib/types";
import UploadForm from "./UploadForm";
import ProcessingStatusBadge from "@/components/ProcessingStatusBadge";
import { updateJob } from "./actions";
import ApplicationRecordsSection from "./ApplicationRecordsSection";
import ParcelCoverageSection from "./ParcelCoverageSection";
import CustomerReportsSection from "./CustomerReportsSection";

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

  const [
    { flightSources, flights },
    customers,
    properties,
    applicationRecords,
    parcelCoverage,
    organization,
    reports,
  ] = await Promise.all([
      listJobFlights(jobId),
      backendFetch<Customer[]>("/api/v1/customers"),
      backendFetch<Property[]>("/api/v1/properties"),
      backendFetch<ApplicationRecord[]>(`/api/v1/jobs/${jobId}/application-records`),
      backendFetch<ParcelCoverage>(`/api/v1/jobs/${jobId}/parcel-coverage`),
      backendFetch<Organization>("/api/v1/organization"),
      backendFetch<CustomerReportSummary[]>(`/api/v1/jobs/${jobId}/reports`),
    ]);
  const boundUpdate = updateJob.bind(null, jobId);

  // The operator thinks in terms of flights, not files (README/UX principle:
  // "Job -> Flights -> Flight -> Source files"). Split the flat file list
  // into: flights (grouped, one entry per Flight, each showing its own
  // source files via flight.source_files), enrichment reports not yet fully
  // resolved into any flight, and everything else still being processed or
  // that failed outright.
  const enrichmentFiles = flightSources.filter((fs) => fs.source_format === "dji_xlsx");
  const otherFiles = flightSources.filter((fs) => fs.source_format !== "dji_xlsx" && !fs.flight_id);

  return (
    <div className="space-y-8">
      <div>
        <Link href="/jobs" className="text-sm text-gray-500 hover:text-gray-700">
          &larr; Jobs
        </Link>
        <h1 className="mt-1 text-lg font-semibold text-gray-900">{job.reference}</h1>
        <p className="text-sm text-gray-500">Status: {job.status}</p>
      </div>

      <section className="max-w-md">
        <h2 className="text-sm font-semibold text-gray-900">Job details</h2>
        <form action={boundUpdate} className="mt-2 space-y-2">
          <input
            name="reference"
            defaultValue={job.reference}
            required
            className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm"
          />
          <div className="flex gap-2">
            <select
              name="customer_id"
              defaultValue={job.customer_id ?? ""}
              className="flex-1 rounded-md border border-gray-300 px-3 py-2 text-sm"
            >
              <option value="">No customer selected</option>
              {customers.map((customer) => (
                <option key={customer.id} value={customer.id}>
                  {customer.name}
                </option>
              ))}
            </select>
            <select
              name="property_id"
              defaultValue={job.property_id ?? ""}
              className="flex-1 rounded-md border border-gray-300 px-3 py-2 text-sm"
            >
              <option value="">No property selected</option>
              {properties.map((property) => (
                <option key={property.id} value={property.id}>
                  {property.name}
                </option>
              ))}
            </select>
          </div>
          <div className="flex gap-2">
            <input
              name="service_requested"
              defaultValue={job.service_requested ?? ""}
              placeholder="Service requested"
              className="flex-1 rounded-md border border-gray-300 px-3 py-2 text-sm"
            />
            <input
              type="date"
              name="planned_date"
              defaultValue={job.planned_date ?? ""}
              className="rounded-md border border-gray-300 px-3 py-2 text-sm"
            />
          </div>
          <textarea
            name="notes"
            defaultValue={job.notes ?? ""}
            rows={2}
            placeholder="Notes"
            className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm"
          />
          <button
            type="submit"
            className="rounded-md bg-gray-900 px-4 py-2 text-sm font-medium text-white"
          >
            Save
          </button>
        </form>
      </section>

      <section>
        <h2 className="text-sm font-semibold text-gray-900">Upload flight data</h2>
        <p className="mt-1 text-sm text-gray-500">
          Upload your drone&apos;s flight log to create a flight, or an additional report (such as a
          task report with pilot/battery details) to add detail to an existing one. Processing happens
          in the background - this page updates automatically.
        </p>
        <div className="mt-3">
          <UploadForm jobId={jobId} />
        </div>
      </section>

      <section>
        <h2 className="text-sm font-semibold text-gray-900">Flights</h2>
        {flights.length > 0 && (
          <p className="mt-1 text-xs text-gray-500">{describeTotals(jobFlightTotals(flights))}</p>
        )}
        {flights.length === 0 ? (
          <p className="mt-2 text-sm text-gray-500">No flights yet - upload a flight log above.</p>
        ) : (
          <ul className="mt-3 divide-y divide-gray-200 rounded-md border border-gray-200 bg-white">
            {flights.map((flight) => (
              <li key={flight.id} className="flex items-center justify-between px-4 py-3">
                <div>
                  <Link
                    href={`/flights/${flight.id}`}
                    className="text-sm font-medium text-gray-900 hover:text-blue-700"
                  >
                    {flight.aircraft_manufacturer ?? "Unknown aircraft"}
                    {flight.aircraft_model ? ` (${flight.aircraft_model})` : ""}
                  </Link>
                  <p className="text-xs text-gray-500">
                    {describeFlightTime(flight)}
                    {" · "}
                    {describeFlightType(flight.flight_type)}
                    {flightFigures(flight).map((figure) => ` · ${figure}`).join("")}
                    {flight.source_files.length > 1 && ` · ${flight.source_files.length} files`}
                  </p>
                </div>
                <Link
                  href={`/flights/${flight.id}`}
                  className="text-sm font-medium text-blue-700 hover:text-blue-900"
                >
                  View flight &rarr;
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>

      <ParcelCoverageSection coverage={parcelCoverage} />

      <ApplicationRecordsSection
        jobId={jobId}
        records={applicationRecords}
        applicationFlightCount={flights.filter((f) => f.flight_type === "application").length}
        organizationTimeZone={organization.time_zone}
      />

      <CustomerReportsSection jobId={jobId} reports={reports} />

      {enrichmentFiles.length > 0 && (
        <section>
          <h2 className="text-sm font-semibold text-gray-900">Additional reports</h2>
          <ul className="mt-3 divide-y divide-gray-200 rounded-md border border-gray-200 bg-white">
            {enrichmentFiles.map((fs) => (
              <li key={fs.source_file_id} className="flex items-center justify-between px-4 py-3">
                <div>
                  <p className="text-sm font-medium text-gray-900">{fs.original_filename}</p>
                  <p className="text-xs text-gray-500">
                    {fs.enrichment_row_count} flight{fs.enrichment_row_count === 1 ? "" : "s"} described
                  </p>
                </div>
                {fs.unresolved_row_count > 0 ? (
                  <Link
                    href={`/jobs/${jobId}/sources/${fs.source_file_id}`}
                    className="rounded-full bg-amber-50 px-2 py-0.5 text-xs font-medium text-amber-700 hover:bg-amber-100"
                  >
                    {fs.unresolved_row_count} need{fs.unresolved_row_count === 1 ? "s" : ""} review &rarr;
                  </Link>
                ) : (
                  <span className="rounded-full bg-green-50 px-2 py-0.5 text-xs font-medium text-green-700">
                    All matched
                  </span>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      {otherFiles.length > 0 && (
        <section>
          <h2 className="text-sm font-semibold text-gray-900">Processing</h2>
          <p className="mt-1 text-xs text-gray-400">
            Files still being processed, or that could not be turned into a flight.
          </p>
          <ul className="mt-3 divide-y divide-gray-200 rounded-md border border-gray-200 bg-white">
            {otherFiles.map((fs) => (
              <li key={fs.source_file_id} className="flex items-center justify-between px-4 py-3">
                <p className="text-sm font-medium text-gray-900">{fs.original_filename}</p>
                {fs.latest_processing_run_id && (
                  <ProcessingStatusBadge
                    runId={fs.latest_processing_run_id}
                    initialStatus={fs.latest_processing_run_status}
                  />
                )}
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
