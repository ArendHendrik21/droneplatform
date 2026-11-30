import Link from "next/link";
import { notFound } from "next/navigation";
import type { FeatureCollection } from "geojson";
import { backendFetch, BackendError } from "@/lib/backend";
import type { DerivationType, FlightDetail, Job, JobFlightSourceSummary, ProvenanceEntry } from "@/lib/types";
import { describeQualityWarning } from "@/lib/qualityWarnings";
import { formatDuration } from "@/lib/flightFigures";
import { describeFlightType, describeMatchStatus, describeSourceRole } from "@/lib/sourceLabels";
import FlightMap from "@/components/FlightMap";
import DataValue from "@/components/DataValue";
import ReprocessControl from "./ReprocessControl";
import FlightTypeControl from "./FlightTypeControl";
import UsePropertyBoundaryButton from "./UsePropertyBoundaryButton";

export default async function FlightDetailPage({
  params,
}: {
  params: Promise<{ flightId: string }>;
}) {
  const { flightId } = await params;

  let flight: FlightDetail;
  let geojson: FeatureCollection;
  let provenance: ProvenanceEntry[];
  try {
    [flight, geojson, provenance] = await Promise.all([
      backendFetch<FlightDetail>(`/api/v1/flights/${flightId}`),
      backendFetch<FeatureCollection>(`/api/v1/flights/${flightId}/map`),
      backendFetch<ProvenanceEntry[]>(`/api/v1/flights/${flightId}/provenance`),
    ]);
  } catch (error) {
    if (error instanceof BackendError && error.status === 404) {
      notFound();
    }
    throw error;
  }

  // Processing status for the flight's primary source, so the reprocess
  // control can reflect an already-in-progress run on page load (e.g. after
  // a refresh) rather than only after the operator clicks the button here.
  // No dedicated backend endpoint for this - composed from the same
  // job-level list the Job page already uses (ADR 0002: a Flight has no
  // ProcessingRun of its own, only its source file(s) do).
  const flightSources = await backendFetch<JobFlightSourceSummary[]>(
    `/api/v1/jobs/${flight.job_id}/flight-sources`
  );
  const primarySource = flight.source_files.find((sf) => sf.role === "primary");
  const primarySourceStatus = flightSources.find((fs) => fs.source_file_id === primarySource?.source_file_id);

  const job = await backendFetch<Job>(`/api/v1/jobs/${flight.job_id}`);

  // Only "source" (read from the file) or "calculated" (derived by this
  // platform) are ever produced today - a field with no matching provenance
  // row (e.g. aircraft_manufacturer, which is inferred from which parser
  // matched rather than read from a labeled field) correctly gets no badge,
  // rather than a guessed one (FLIGHT_DATA_SPEC.md §8, §15).
  const findProvenance = (fieldName: string) => provenance.find((p) => p.field_name === fieldName) ?? null;
  const derivationOf = (fieldName: string): DerivationType | null =>
    findProvenance(fieldName)?.derivation_type ?? null;

  // Spray/spread width is extracted from the source and used in the coverage
  // calculation, but is not itself a Flight column - it's only carried as a
  // provenance record. Read it from there rather than adding a schema column
  // just to display it.
  const swathWidth = findProvenance("swath_width_m");

  return (
    <div className="page">
      <div>
        <Link href={`/jobs/${flight.job_id}`} className="text-sm text-muted hover:text-ink">
          &larr; Job
        </Link>
        <div className="mt-1 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="page-title">
              Flight - {flight.aircraft_manufacturer ?? "Unknown aircraft"}
              {flight.aircraft_model ? ` (${flight.aircraft_model})` : ""}
            </h1>
            <p className="text-sm text-muted">
              {flight.started_at
                ? new Date(flight.started_at).toLocaleString()
                : flight.filename_timestamp
                  ? `${flight.filename_timestamp.slice(0, 16).replace("T", " ")} (from file name, time zone unconfirmed)`
                  : "Date unknown"}
              {" · "}
{describeFlightType(flight.flight_type)}
            </p>
          </div>
          <ReprocessControl
            flightId={flight.id}
            initialRunId={primarySourceStatus?.latest_processing_run_id ?? null}
            initialStatus={primarySourceStatus?.latest_processing_run_status ?? null}
          />
        </div>
        <div className="mt-2">
          <FlightTypeControl flightId={flight.id} flightType={flight.flight_type} />
        </div>
        <a
          href={`/api/flights/${flight.id}/export`}
          className="mt-2 inline-block text-action"
        >
          Download structured export &darr;
        </a>
      </div>

      {flight.quality_warnings.length > 0 && (
        <div>
          <h2 className="section-title">Data quality notes</h2>
          <ul className="section-body list-inside list-disc space-y-1 text-sm text-muted">
            {flight.quality_warnings.map((w) => (
              <li key={w}>{describeQualityWarning(w)}</li>
            ))}
          </ul>
        </div>
      )}

      <section>
        <h2 className="section-title">Map</h2>
        <div className="mt-2">
          <FlightMap geojson={geojson} />
        </div>
        {flight.has_field_boundary && job.property_id && (
          <div className="mt-2">
            <UsePropertyBoundaryButton
              flightId={flight.id}
              propertyId={job.property_id}
              propertyName={job.property_name}
            />
          </div>
        )}
      </section>

      <div className="grid grid-cols-1 gap-6 sm:grid-cols-2">
        <section>
          <h2 className="section-title">Aircraft</h2>
          <dl className="mt-2 space-y-1 text-sm">
            <DataValue label="Manufacturer" value={flight.aircraft_manufacturer} />
            <DataValue
              label="Model"
              value={flight.aircraft_model}
              derivation={derivationOf("aircraft_model")}
            />
            <DataValue
              label="Identifier"
              value={flight.aircraft_identifier}
              derivation={derivationOf("aircraft_identifier")}
            />
          </dl>
        </section>

        <section>
          <h2 className="section-title">Mission</h2>
          <p className="mt-1 text-xs text-faint">
            The mission/document name recorded in the source file - not a structured treatment
            classification.
          </p>
          <dl className="mt-2 space-y-1 text-sm">
            <DataValue label="Mission name" value={flight.task_type} derivation={derivationOf("task_type")} />
          </dl>
        </section>

        <section>
          <h2 className="section-title">Timing</h2>
          <dl className="mt-2 space-y-1 text-sm">
            <DataValue label="Started" value={flight.started_at} />
            <DataValue label="Ended" value={flight.ended_at} />
            <DataValue
              label="Duration"
              value={formatDuration(flight.duration_seconds)}
              derivation={derivationOf("duration_seconds")}
            />
          </dl>
        </section>

        <section>
          <h2 className="section-title">Coverage</h2>
          <dl className="mt-2 space-y-1 text-sm">
            <DataValue
              label="Field area"
              value={flight.field_area_m2 !== null ? `${(flight.field_area_m2 / 10_000).toFixed(2)} ha` : null}
              derivation={derivationOf("field_area_m2")}
            />
            <DataValue
              label="Covered area"
              value={
                flight.covered_area_m2 !== null ? `${(flight.covered_area_m2 / 10_000).toFixed(2)} ha` : null
              }
              derivation={derivationOf("covered_area_m2")}
            />
            <DataValue
              label="Coverage"
              value={flight.coverage_percentage !== null ? `${flight.coverage_percentage.toFixed(1)}%` : null}
              derivation={derivationOf("coverage_percentage")}
            />
            {flight.calculation_crs && (
              <p className="text-xs text-faint">Calculated in {flight.calculation_crs}</p>
            )}
          </dl>
        </section>

        <section>
          <h2 className="section-title">Application</h2>
          <dl className="mt-2 space-y-1 text-sm">
            <DataValue
              label="Product"
              value={flight.application_product}
              derivation={derivationOf("application_product")}
            />
            <DataValue
              label="Spray liquid"
              value={flight.application_volume_liters !== null ? `${flight.application_volume_liters} L` : null}
              derivation={derivationOf("application_volume_liters")}
            />
            <DataValue
              label="Spray rate (liquid)"
              value={
                flight.application_dosage_value !== null
                  ? `${flight.application_dosage_value} ${flight.application_dosage_unit ?? ""}`.trim()
                  : null
              }
              derivation={derivationOf("application_dosage_value")}
            />
            <DataValue
              label="Spray/spread width"
              value={swathWidth ? `${swathWidth.normalized_value} ${swathWidth.normalized_unit ?? ""}`.trim() : null}
              derivation={swathWidth?.derivation_type}
            />
          </dl>
        </section>

        <section>
          <h2 className="section-title">Pilot / operator</h2>
          <p className="mt-1 text-xs text-faint">
            Internal operational information, not included in customer-facing exports.
          </p>
          <dl className="mt-2 space-y-1 text-sm">
            <DataValue label="Pilot" value={flight.pilot_name} derivation={derivationOf("pilot_name")} />
          </dl>
        </section>

        <section>
          <h2 className="section-title">Provenance</h2>
          <p className="mt-2 text-sm text-muted">
            <Link href={`/flights/${flight.id}/provenance`} className="link">
              View where every value came from &rarr;
            </Link>
          </p>
        </section>
      </div>

      <section>
        <h2 className="section-title">Source files</h2>
        <p className="mt-1 text-xs text-faint">
          Every uploaded file that defines or adds detail to this flight.
        </p>
        <ul className="mt-2 list">
          {flight.source_files.map((sf) => (
            <li
              key={`${sf.source_file_id}-${sf.source_row_index}`}
              className="row text-sm"
            >
              <div>
                <p className="font-medium text-ink">{sf.original_filename}</p>
                <p className="text-xs text-muted">{describeSourceRole(sf.role)}</p>
              </div>
              <span
                className={`text-xs ${sf.match_status === "matched" ? "text-muted" : "text-warn"}`}
              >
                {describeMatchStatus(sf.match_status)}
              </span>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
