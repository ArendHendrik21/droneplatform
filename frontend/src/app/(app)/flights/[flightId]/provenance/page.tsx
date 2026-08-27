import Link from "next/link";
import { backendFetch } from "@/lib/backend";

interface ProvenanceEntry {
  field_name: string;
  derivation_type: string;
  source_field: string | null;
  source_value: string | null;
  normalized_value: string | null;
  normalized_unit: string | null;
  calculation_method: string | null;
  calculation_crs: string | null;
  parser_version: string | null;
}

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
      <Link href={`/flights/${flightId}`} className="text-sm text-gray-500 hover:text-gray-700">
        &larr; Flight
      </Link>
      <h1 className="text-lg font-semibold text-gray-900">Provenance</h1>

      <div className="overflow-x-auto rounded-md border border-gray-200 bg-white">
        <table className="min-w-full divide-y divide-gray-200 text-sm">
          <thead>
            <tr className="text-left text-xs font-medium uppercase text-gray-500">
              <th className="px-4 py-2">Field</th>
              <th className="px-4 py-2">Type</th>
              <th className="px-4 py-2">Value</th>
              <th className="px-4 py-2">Method / source field</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-gray-100">
            {entries.map((e, i) => (
              <tr key={i}>
                <td className="px-4 py-2 font-medium text-gray-900">{e.field_name}</td>
                <td className="px-4 py-2">
                  <span
                    className={
                      e.derivation_type === "calculated"
                        ? "rounded bg-green-50 px-1.5 py-0.5 text-xs text-green-700"
                        : "rounded bg-blue-50 px-1.5 py-0.5 text-xs text-blue-700"
                    }
                  >
                    {e.derivation_type}
                  </span>
                </td>
                <td className="px-4 py-2 text-gray-700">
                  {e.normalized_value ?? e.source_value ?? "-"}
                  {e.normalized_unit ? ` ${e.normalized_unit}` : ""}
                </td>
                <td className="px-4 py-2 text-gray-500">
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
