import Link from "next/link";
import FlightMap from "@/components/FlightMap";
import {
  STATUS_EXPLANATION,
  coverageMap,
  describeCoverageWarning,
  flightsSprayingOutside,
  formatArea,
  formatPercentage,
} from "@/lib/parcelCoverage";
import type { ParcelCoverage } from "@/lib/types";

// Does the job's work match the registered parcel? (docs/adr/0006-parcel-coverage.md)
// Calculated from each flight's route and spray width, never from the
// vendor's own reported area - the figures are labelled as calculated.
export default function ParcelCoverageSection({ coverage }: { coverage: ParcelCoverage }) {
  if (coverage.status !== "ok") {
    return (
      <section>
        <h2 className="text-sm font-semibold text-gray-900">Parcel coverage</h2>
        <p className="mt-2 text-sm text-gray-500">{STATUS_EXPLANATION[coverage.status]}</p>
        {coverage.status === "no_boundary" && coverage.property_id && (
          <Link
            href={`/properties/${coverage.property_id}`}
            className="mt-1 inline-block text-sm font-medium text-blue-700 hover:text-blue-900"
          >
            Go to the property &rarr;
          </Link>
        )}
      </section>
    );
  }

  const outsideFlights = flightsSprayingOutside(coverage);
  const stats: [string, string, string?][] = [
    ["Parcel", formatArea(coverage.parcel_area_m2), `boundary version ${coverage.boundary_version}`],
    ["Covered", formatArea(coverage.covered_m2), formatPercentage(coverage.coverage_percentage)],
    ["Not covered", formatArea(coverage.uncovered_m2)],
    ["Sprayed outside the parcel", formatArea(coverage.sprayed_outside_m2)],
    // The KML has no pump on/off: transits to and from the take-off point
    // count as covered, so this is an upper bound, not a measured double dose.
    ["Covered more than once", formatArea(coverage.overlap_m2), "incl. transit flights"],
  ];

  return (
    <section>
      <h2 className="text-sm font-semibold text-gray-900">Parcel coverage</h2>
      <p className="mt-1 text-xs text-gray-400">
        Calculated from {coverage.application_flight_count} application flight
        {coverage.application_flight_count === 1 ? "" : "s"} (route &times; spray width) against the
        property&apos;s current boundary · {coverage.calculation_crs} · method v{coverage.algorithm_version}
      </p>
      <dl className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-5">
        {stats.map(([label, value, detail]) => (
          <div key={label} className="rounded-md border border-gray-200 bg-white px-3 py-2">
            <dt className="text-xs text-gray-500">{label}</dt>
            <dd className="text-sm font-semibold text-gray-900">{value}</dd>
            {detail && <dd className="text-xs text-gray-500">{detail}</dd>}
          </div>
        ))}
      </dl>
      {coverage.warnings.length > 0 && (
        <ul className="mt-3 space-y-1">
          {coverage.warnings.map((code) => (
            <li key={code} className="rounded-md bg-amber-50 px-3 py-2 text-xs text-amber-800">
              {describeCoverageWarning(code)}
            </li>
          ))}
        </ul>
      )}
      <div className="mt-3">
        <FlightMap geojson={coverageMap(coverage)} />
        <p className="mt-1 text-xs text-gray-500">
          Green: covered · amber: not covered · red: sprayed outside the parcel · blue line: parcel
          boundary
        </p>
      </div>
      {outsideFlights.length > 0 && (
        <div className="mt-3">
          <h3 className="text-xs font-semibold text-gray-700">Flights spraying outside the parcel</h3>
          <ul className="mt-1 space-y-1">
            {outsideFlights.map((f) => (
              <li key={f.flight_id} className="text-xs text-gray-600">
                <Link href={`/flights/${f.flight_id}`} className="text-blue-700 hover:text-blue-900">
                  Flight
                </Link>{" "}
                · {formatArea(f.outside_m2)} outside, {formatArea(f.inside_m2)} inside
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
