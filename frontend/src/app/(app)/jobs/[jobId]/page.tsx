import Link from "next/link";
import type { Feature } from "geojson";
import { notFound } from "next/navigation";
import { backendFetch, BackendError } from "@/lib/backend";
import { listJobFlights } from "@/lib/jobFlights";
import { describeFlightType } from "@/lib/sourceLabels";
import { describeTotals, flightFigures, flightTimeLabel, jobFlightTotals } from "@/lib/flightFigures";
import { formatDay } from "@/lib/dates";
import type {
  ApplicationRecord,
  Customer,
  CustomerReportSummary,
  CommercialSummary,
  JobCompletion,
  StoredDocument,
  ComplianceChecklist,
  ObservationPhoto,
  JobFile,
  Job,
  Observation,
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
import ObservationsSection from "./ObservationsSection";
import CommercialSection from "./CommercialSection";
import CompletionSection from "./CompletionSection";
import ComplianceSection from "./ComplianceSection";
import DocumentsSection from "../../documents/DocumentsSection";
import DossierSection from "./DossierSection";
import { JOB_KINDS } from "@/lib/documents";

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
    observations,
    commercial,
    completion,
    documents,
    compliance,
    observationPhotos,
    files,
  ] = await Promise.all([
      listJobFlights(jobId),
      backendFetch<Customer[]>("/api/v1/customers"),
      backendFetch<Property[]>("/api/v1/properties"),
      backendFetch<ApplicationRecord[]>(`/api/v1/jobs/${jobId}/application-records`),
      backendFetch<ParcelCoverage>(`/api/v1/jobs/${jobId}/parcel-coverage`),
      backendFetch<Organization>("/api/v1/organization"),
      backendFetch<CustomerReportSummary[]>(`/api/v1/jobs/${jobId}/reports`),
      backendFetch<Observation[]>(`/api/v1/jobs/${jobId}/observations`),
      backendFetch<CommercialSummary>(`/api/v1/jobs/${jobId}/commercial`),
      backendFetch<JobCompletion>(`/api/v1/jobs/${jobId}/completion`),
      backendFetch<StoredDocument[]>(`/api/v1/documents?job_id=${jobId}`),
      backendFetch<ComplianceChecklist>(`/api/v1/jobs/${jobId}/compliance`),
      backendFetch<ObservationPhoto[]>(`/api/v1/jobs/${jobId}/observation-photos`),
      backendFetch<JobFile[]>(`/api/v1/jobs/${jobId}/files`),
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

  const boundaryFeature =
    ((parcelCoverage.map as { features?: Feature[] } | null)?.features ?? []).find(
      (f) => f.properties?.layer === "parcel_boundary"
    ) ?? null;

  const facts = [
    job.customer_name,
    job.property_name,
    job.service_requested,
    job.planned_date ? `planned ${formatDay(job.planned_date)}` : null,
    job.status === "completed" ? "completed" : null,
  ].filter(Boolean);

  return (
    <div className="page">
      <div>
        <Link href="/jobs" className="text-sm text-muted hover:text-ink">
          &larr; Jobs
        </Link>
        <h1 className="page-title mt-2">{job.reference}</h1>
        <p className="meta mt-1">{facts.length > 0 ? facts.join(" · ") : "No customer or parcel yet"}</p>

        <details className="mt-3">
          <summary className="text-action">Edit job details</summary>
          <form action={boundUpdate} className="mt-3 max-w-xl space-y-2">
            <input
              name="reference"
              defaultValue={job.reference}
              required
              aria-label="Reference"
              className="w-full field"
            />
            <div className="flex gap-2">
              <select
                name="customer_id"
                defaultValue={job.customer_id ?? ""}
                aria-label="Customer"
                className="flex-1 field"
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
                aria-label="Property"
                className="flex-1 field"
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
                className="flex-1 field"
              />
              <input
                type="date"
                name="planned_date"
                defaultValue={job.planned_date ?? ""}
                aria-label="Planned date"
                className="field"
              />
            </div>
            <textarea
              name="notes"
              defaultValue={job.notes ?? ""}
              rows={2}
              placeholder="Notes"
              className="w-full field"
            />
            <button type="submit" className="btn">
              Save
            </button>
          </form>
        </details>
        {job.notes && <p className="meta mt-3 max-w-2xl whitespace-pre-line">{job.notes}</p>}
      </div>

      <ParcelCoverageSection coverage={parcelCoverage} />

      <section id="flights" className="scroll-mt-6">
        <div className="flex items-baseline justify-between gap-6">
          <h2 className="section-title">Flights</h2>
          {flights.length > 0 && (
            <p className="fine numbers text-right">{describeTotals(jobFlightTotals(flights))}</p>
          )}
        </div>
        {flights.length === 0 ? (
          <p className="meta section-body">No flights yet - upload a flight log below.</p>
        ) : (
          <table className="section-body numbers w-full text-left text-sm">
            <thead className="border-b border-rule text-xs text-muted">
              <tr>
                <th className="py-2 pr-4 font-normal">Time</th>
                <th className="hidden py-2 pr-4 font-normal sm:table-cell">Aircraft</th>
                <th className="py-2 pr-4 font-normal">Type</th>
                <th className="py-2 font-normal">Figures</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-rule border-b border-rule">
              {flights.map((flight) => (
                <tr key={flight.id}>
                  <td className="py-2.5 pr-4 align-top">
                    <Link href={`/flights/${flight.id}`} className="link">
                      {flightTimeLabel(flight).text}
                    </Link>
                  </td>
                  <td className="hidden py-2.5 pr-4 align-top sm:table-cell">
                    {flight.aircraft_manufacturer ?? "Unknown aircraft"}
                    {flight.aircraft_model ? ` (${flight.aircraft_model})` : ""}
                  </td>
                  <td className="py-2.5 pr-4 align-top">{describeFlightType(flight.flight_type)}</td>
                  <td className="py-2.5 align-top text-muted">
                    {flightFigures(flight).join(" · ")}
                    {flight.source_files.length > 1 && ` · ${flight.source_files.length} files`}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {flights.some((f) => flightTimeLabel(f).fromFileName) && (
          <p className="fine mt-2">* Time from the drone&apos;s file name; its time zone is not confirmed.</p>
        )}
        <details className="mt-4" open={flights.length === 0}>
          <summary className="text-action">Upload flight data</summary>
          <p className="fine mt-2 max-w-2xl">
            Your drone&apos;s flight logs (KML/KMZ, several at once) create flights; a task report (XLSX) adds
            detail to existing flights. After uploading you see what was read and what the dossier still lacks.
          </p>
          <div className="mt-3">
            <UploadForm jobId={jobId} />
          </div>
        </details>
      </section>

      {otherFiles.length > 0 && (
        <section className="-mt-6">
          <h2 className="sub-title">Files in processing</h2>
          <p className="fine mt-1">Still being processed, or could not be turned into a flight.</p>
          <ul className="section-body list">
            {otherFiles.map((fs) => (
              <li key={fs.source_file_id} className="row">
                <p className="text-sm font-medium text-ink">{fs.original_filename}</p>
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

      <ObservationsSection
        jobId={jobId}
        propertyId={job.property_id}
        observations={observations}
        boundary={boundaryFeature}
        photos={observationPhotos}
      />

      <ApplicationRecordsSection
        jobId={jobId}
        records={applicationRecords}
        applicationFlightCount={flights.filter((f) => f.flight_type === "application").length}
        organizationTimeZone={organization.time_zone}
      />

      <CustomerReportsSection
        jobId={jobId}
        reports={reports}
        defaultLanguage={customers.find((c) => c.id === job.customer_id)?.report_language ?? "nl"}
      />

      <CommercialSection jobId={jobId} summary={commercial} />

      {enrichmentFiles.length > 0 && (
        <section>
          <h2 className="section-title">Additional reports</h2>
          <ul className="section-body list">
            {enrichmentFiles.map((fs) => (
              <li key={fs.source_file_id} className="row">
                <div>
                  <p className="text-sm font-medium text-ink">{fs.original_filename}</p>
                  <p className="text-xs text-muted">
                    {fs.enrichment_row_count} flight{fs.enrichment_row_count === 1 ? "" : "s"} described
                  </p>
                </div>
                {fs.unresolved_row_count > 0 ? (
                  <Link
                    href={`/jobs/${jobId}/sources/${fs.source_file_id}`}
                    className="text-sm text-warn underline-offset-4 hover:underline"
                  >
                    {fs.unresolved_row_count} need{fs.unresolved_row_count === 1 ? "s" : ""} review &rarr;
                  </Link>
                ) : (
                  <span className="text-sm text-muted">
                    All matched
                  </span>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      <ComplianceSection jobId={jobId} propertyId={job.property_id} checklist={compliance} />

      <DocumentsSection
        title="Documents"
        documents={documents}
        target={{ jobId, path: `/jobs/${jobId}` }}
        kinds={JOB_KINDS}
        today={new Date().toISOString().slice(0, 10)}
      />

      <DossierSection jobId={jobId} files={files} />

      <CompletionSection jobId={jobId} completion={completion} />
    </div>
  );
}
