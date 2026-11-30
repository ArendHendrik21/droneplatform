import Link from "next/link";
import { backendFetch } from "@/lib/backend";
import { DerivationBadge } from "@/components/DataValue";
import type { ProvenanceEntry } from "@/lib/types";

// FLIGHT_DATA_SPEC.md §15: "Where did this number come from?" - every
// important displayed value must be traceable to this page.
export default async function FlightProvenancePage({
  params,
}: {
  params: Promise<{ flightId: string }>;
}) {
  const { flightId } = await params;
  const entries = await backendFetch<ProvenanceEntry[]>(`/api/v1/flights/${flightId}/provenance`);

  return (
    <div className="space-y-4">
      <Link href={`/flights/${flightId}`} className="text-sm text-muted hover:text-ink">
        &larr; Flight
      </Link>
      <h1 className="page-title">Provenance</h1>

      <div className="overflow-x-auto rounded-md border border-rule bg-white">
        <table className="min-w-full divide-y divide-rule text-sm">
          <thead>
            <tr className="text-left text-xs font-medium uppercase text-muted">
              <th className="px-4 py-2">Field</th>
              <th className="px-4 py-2">Type</th>
              <th className="px-4 py-2">Value</th>
              <th className="px-4 py-2">Method / source field</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-rule">
            {entries.map((e, i) => (
              <tr key={i}>
                <td className="px-4 py-2 font-medium text-ink">{e.field_name}</td>
                <td className="px-4 py-2">
                  <DerivationBadge type={e.derivation_type} />
                </td>
                <td className="px-4 py-2 text-ink">
                  {e.normalized_value ?? e.source_value ?? "-"}
                  {e.normalized_unit ? ` ${e.normalized_unit}` : ""}
                </td>
                <td className="px-4 py-2 text-muted">
                  {e.calculation_method ?? e.source_field ?? "-"}
                  {e.calculation_crs ? ` (${e.calculation_crs})` : ""}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
