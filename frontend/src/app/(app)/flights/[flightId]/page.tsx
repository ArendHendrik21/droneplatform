import Link from "next/link";
import { notFound } from "next/navigation";
import type { FeatureCollection } from "geojson";
import { backendFetch, BackendError } from "@/lib/backend";
import type { DerivationType, FlightDetail, Job, JobFlightSourceSummary, ProvenanceEntry } from "@/lib/types";
import { describeQualityWarning } from "@/lib/qualityWarnings";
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
    <div className="space-y-8">
      <div>
        <Link href={`/jobs/${flight.job_id}`} className="text-sm text-gray-500 hover:text-gray-700">
          &larr; Job
        </Link>
        <div className="mt-1 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-lg font-semibold text-gray-900">
              Flight - {flight.aircraft_manufacturer ?? "Unknown aircraft"}
              {flight.aircraft_model ? ` (${flight.aircraft_model})` : ""}
            </h1>
            <p className="text-sm text-gray-500">
              {flight.started_at ? new Date(flight.started_at).toLocaleString() : "Date unknown"}
              {" · "}
              <span className="rounded-full bg-gray-100 px-2 py-0.5 text-xs font-medium text-gray-700">
                {describeFlightType(flight.flight_type)}
              </span>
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
          className="mt-2 inline-block text-sm font-medium text-blue-700 hover:text-blue-900"
        >
          Download structured export &darr;
        </a>
      </div>

      {flight.quality_warnings.length > 0 && (
        <div className="rounded-md border border-amber-300 bg-amber-50 p-4">
          <h2 className="text-sm font-semibold text-amber-800">Data quality notes</h2>
          <ul className="mt-1 list-inside list-disc text-sm text-amber-800">
            {flight.quality_warnings.map((w) => (
              <li key={w}>{describeQualityWarning(w)}</li>
            ))}
          </ul>
        </div>
      )}

      <section>
        <h2 className="text-sm font-semibold text-gray-900">Map</h2>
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
          <h2 className="text-sm font-semibold text-gray-900">Aircraft</h2>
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
          <h2 className="text-sm font-semibold text-gray-900">Mission</h2>
          <p className="mt-1 text-xs text-gray-400">
            The mission/document name recorded in the source file - not a structured treatment
            classification.
          </p>
          <dl className="mt-2 space-y-1 text-sm">
            <DataValue label="Mission name" value={flight.task_type} derivation={derivationOf("task_type")} />
          </dl>
        </section>

        <section>
          <h2 className="text-sm font-semibold text-gray-900">Timing</h2>
          <dl className="mt-2 space-y-1 text-sm">
            <DataValue label="Started" value={flight.started_at} />
            <DataValue label="Ended" value={flight.ended_at} />
            <DataValue
              label="Duration"
              value={flight.duration_seconds !== null ? `${Math.round(flight.duration_seconds)} s` : null}
              derivation={derivationOf("duration_seconds")}
            />
          </dl>
        </section>

        <section>
          <h2 className="text-sm font-semibold text-gray-900">Coverage</h2>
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
              <p className="text-xs text-gray-400">Calculated in {flight.calculation_crs}</p>
            )}
          </dl>
        </section>

        <section>
          <h2 className="text-sm font-semibold text-gray-900">Application</h2>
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
          <h2 className="text-sm font-semibold text-gray-900">Pilot / operator</h2>
          <p className="mt-1 text-xs text-gray-400">
            Internal operational information, not included in customer-facing exports.
          </p>
          <dl className="mt-2 space-y-1 text-sm">
            <DataValue label="Pilot" value={flight.pilot_name} derivation={derivationOf("pilot_name")} />
          </dl>
        </section>

        <section>
          <h2 className="text-sm font-semibold text-gray-900">Provenance</h2>
          <p className="mt-2 text-sm text-gray-500">
            <Link href={`/flights/${flight.id}/provenance`} className="text-blue-700 hover:text-blue-900">
              View where every value came from &rarr;
            </Link>
          </p>
        </section>
      </div>

      <section>
        <h2 className="text-sm font-semibold text-gray-900">Source files</h2>
        <p className="mt-1 text-xs text-gray-400">
          Every uploaded file that defines or adds detail to this flight.
        </p>
        <ul className="mt-2 divide-y divide-gray-200 rounded-md border border-gray-200 bg-white">
          {flight.source_files.map((sf) => (
            <li
              key={`${sf.source_file_id}-${sf.source_row_index}`}
              className="flex items-center justify-between px-4 py-3 text-sm"
            >
              <div>
                <p className="font-medium text-gray-900">{sf.original_filename}</p>
                <p className="text-xs text-gray-500">{describeSourceRole(sf.role)}</p>
              </div>
              <span
                className={`rounded-full px-2 py-0.5 text-xs font-medium ${
                  sf.match_status === "matched"
                    ? "bg-green-50 text-green-700"
                    : "bg-amber-50 text-amber-700"
                }`}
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
