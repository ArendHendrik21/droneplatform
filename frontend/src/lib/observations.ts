import type { ObservationCategory, ObservationSeverity, ObservationStatus } from "@/lib/types";

// Observations (docs/adr/0009-observations.md): what the operator saw, where.

export const OBSERVATION_CATEGORIES: { value: ObservationCategory; label: string }[] = [
  { value: "crop_condition", label: "Crop condition" },
  { value: "damage", label: "Damage" },
  { value: "weeds", label: "Weeds" },
  { value: "water", label: "Water" },
  { value: "obstacle", label: "Obstacle" },
  { value: "other", label: "Other" },
];

export const OBSERVATION_SEVERITIES: { value: ObservationSeverity; label: string }[] = [
  { value: "low", label: "Low" },
  { value: "medium", label: "Medium" },
  { value: "high", label: "High" },
];

export const STATUS_LABEL: Record<ObservationStatus, string> = {
  proposed: "Proposal - not yet reviewed",
  accepted: "Signed",
  amended: "Signed, amended",
  rejected: "Rejected",
};

export function categoryLabel(value: ObservationCategory): string {
  return OBSERVATION_CATEGORIES.find((c) => c.value === value)?.label ?? value;
}

export interface ObservationPayload {
  id: string;
  property_id: string;
  job_id: string | null;
  geometry: { type: "Point"; coordinates: [number, number] };
  observed_at: string;
  category: ObservationCategory;
  description: string;
  severity: ObservationSeverity | null;
}

// The form carries the device-made id (so a resend is recognised), the
// picked point, and the moment of observation as an ISO instant computed in
// the browser - the device's own clock and offset.
export function observationPayloadFromForm(
  formData: FormData,
  context: { propertyId: string; jobId: string | null }
): ObservationPayload {
  const id = String(formData.get("id") ?? "");
  if (!/^[0-9a-f-]{36}$/i.test(id)) throw new Error("Missing observation id - reload the page");
  const lng = Number(formData.get("lng"));
  const lat = Number(formData.get("lat"));
  if (!formData.get("lng") || !formData.get("lat") || !Number.isFinite(lng) || !Number.isFinite(lat)) {
    throw new Error("Pick the spot on the map or use your location");
  }
  const description = String(formData.get("description") ?? "").trim();
  if (!description) throw new Error("Describe what you saw");
  const category = String(formData.get("category") ?? "") as ObservationCategory;
  if (!OBSERVATION_CATEGORIES.some((c) => c.value === category)) throw new Error("Choose a category");
  const severityRaw = String(formData.get("severity") ?? "");
  const severity = OBSERVATION_SEVERITIES.some((s) => s.value === severityRaw)
    ? (severityRaw as ObservationSeverity)
    : null;
  const observedAt = String(formData.get("observed_at") ?? "");
  if (!observedAt || Number.isNaN(Date.parse(observedAt))) throw new Error("Missing observation time");
  return {
    id,
    property_id: context.propertyId,
    job_id: context.jobId,
    geometry: { type: "Point", coordinates: [lng, lat] },
    observed_at: new Date(observedAt).toISOString(),
    category,
    description,
    severity,
  };
}
