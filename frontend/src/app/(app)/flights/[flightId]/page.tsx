import Link from "next/link";
import { notFound } from "next/navigation";
import type { FeatureCollection } from "geojson";
import { backendFetch, BackendError } from "@/lib/backend";
import type { FlightDetail } from "@/lib/types";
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
  try {
    [flight, geojson] = await Promise.all([
      backendFetch<FlightDetail>(`/api/v1/flights/${flightId}`),
      backendFetch<FeatureCollection>(`/api/v1/flights/${flightId}/map`),
    ]);
  } catch (error) {
    if (error instanceof BackendError && error.status === 404) {
      notFound();
    }
    throw error;
  }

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
              <li key={w}>{w}</li>
            ))}
          </ul>
        </div>
      )}

      <div className="grid grid-cols-1 gap-6 sm:grid-cols-2">
        <section>
          <h2 className="text-sm font-semibold text-gray-900">Timing</h2>
          <dl className="mt-2 space-y-1 text-sm">
            <DataValue label="Started" value={flight.started_at} />
            <DataValue label="Ended" value={flight.ended_at} />
            <DataValue
              label="Duration"
              value={flight.duration_seconds !== null ? `${Math.round(flight.duration_seconds)} s` : null}
            />
          </dl>
        </section>

        <section>
          <h2 className="text-sm font-semibold text-gray-900">Coverage</h2>
          <dl className="mt-2 space-y-1 text-sm">
            <DataValue
              label="Field area"
              value={flight.field_area_m2 !== null ? `${(flight.field_area_m2 / 10_000).toFixed(2)} ha` : null}
            />
            <DataValue
              label="Covered area"
              value={
                flight.covered_area_m2 !== null ? `${(flight.covered_area_m2 / 10_000).toFixed(2)} ha` : null
              }
            />
            <DataValue
              label="Coverage"
              value={flight.coverage_percentage !== null ? `${flight.coverage_percentage.toFixed(1)}%` : null}
            />
            {flight.calculation_crs && (
              <p className="text-xs text-gray-400">Calculated in {flight.calculation_crs}</p>
            )}
          </dl>
        </section>

        <section>
          <h2 className="text-sm font-semibold text-gray-900">Application</h2>
          <dl className="mt-2 space-y-1 text-sm">
            <DataValue label="Product" value={flight.application_product} />
            <DataValue
              label="Volume"
              value={flight.application_volume_liters !== null ? `${flight.application_volume_liters} L` : null}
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
