import type { DerivationType } from "@/lib/types";

// FLIGHT_DATA_SPEC.md §8: every displayed value must be traceable to one of
// these classifications. Only "source" (read directly from the uploaded
// file) and "calculated" (derived by this platform, e.g. coverage geometry)
// are ever actually produced today (app/flights/normalization/service.py) -
// the other two are styled for when a future feature starts using them.
const DERIVATION_LABEL: Record<DerivationType, string> = {
  source: "source",
  calculated: "calculated",
  inferred: "inferred",
  user_entered: "entered",
  external_reference: "external",
};

// Provenance is read, not decorated: small muted text after the value.
const DERIVATION_STYLE: Record<DerivationType, string> = {
  source: "text-faint",
  calculated: "text-faint",
  inferred: "text-warn",
  user_entered: "text-faint",
  external_reference: "text-faint",
};

export function DerivationBadge({ type }: { type: DerivationType }) {
  return (
    <span className={`text-xs ${DERIVATION_STYLE[type]}`}>
      {DERIVATION_LABEL[type]}
    </span>
  );
}

// FLIGHT_DATA_SPEC.md §20: unavailable data must read as "Not available",
// never as 0 or a blank field that looks like a measured zero.
export default function DataValue({
  label,
  value,
  derivation,
}: {
  label: string;
  value: string | null;
  derivation?: DerivationType | null;
}) {
  return (
    <div className="flex items-center justify-between gap-4">
      <dt className="flex items-center gap-1.5 text-muted">
        {label}
        {derivation && <DerivationBadge type={derivation} />}
      </dt>
      <dd className={value === null ? "italic text-faint" : "text-ink"}>
        {value ?? "Not available in uploaded flight data"}
      </dd>
    </div>
  );
}
