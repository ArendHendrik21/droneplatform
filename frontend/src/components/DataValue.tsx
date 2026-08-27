// FLIGHT_DATA_SPEC.md §20: unavailable data must read as "Not available",
// never as 0 or a blank field that looks like a measured zero.
export default function DataValue({ label, value }: { label: string; value: string | null }) {
  return (
    <div className="flex justify-between gap-4">
      <dt className="text-gray-500">{label}</dt>
      <dd className={value === null ? "italic text-gray-400" : "text-gray-900"}>
        {value ?? "Not available in uploaded flight data"}
      </dd>
    </div>
  );
}
