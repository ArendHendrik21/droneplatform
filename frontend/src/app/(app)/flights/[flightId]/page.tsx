import Link from "next/link";
import { notFound } from "next/navigation";
import type { FeatureCollection } from "geojson";
import { backendFetch, BackendError } from "@/lib/backend";
import type { DerivationType, FlightDetail, ProvenanceEntry } from "@/lib/types";
import { describeQualityWarning } from "@/lib/qualityWarnings";
import FlightMap from "@/components/FlightMap";
import DataValue from "@/components/DataValue";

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
        <h1 className="mt-1 text-lg font-semibold text-gray-900">
          Flight - {flight.aircraft_manufacturer ?? "Unknown aircraft"}
          {flight.aircraft_model ? ` (${flight.aircraft_model})` : ""}
        </h1>
        <p className="text-sm text-gray-500">
          Source: {flight.source_format} &middot; parser v{flight.parser_version} &middot; dataset
          v{flight.result_dataset_version}
        </p>
        <a
          href={`/api/flights/${flight.id}/export`}
          className="mt-2 inline-block text-sm font-medium text-blue-700 hover:text-blue-900"
        >
          Download structured export &darr;
        </a>
      </div>

      <FlightMap geojson={geojson} />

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
              label="Volume"
              value={flight.application_volume_liters !== null ? `${flight.application_volume_liters} L` : null}
              derivation={derivationOf("application_volume_liters")}
            />
            <DataValue
              label="Dosage rate"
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
          <h2 className="text-sm font-semibold text-gray-900">Provenance</h2>
          <p className="mt-2 text-sm text-gray-500">
            <Link href={`/flights/${flight.id}/provenance`} className="text-blue-700 hover:text-blue-900">
              View where every value came from &rarr;
            </Link>
          </p>
        </section>
      </div>
    </div>
  );
}
