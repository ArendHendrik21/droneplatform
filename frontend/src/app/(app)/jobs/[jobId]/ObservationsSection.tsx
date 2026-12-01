"use client";

import Link from "next/link";
import { useActionState, useMemo, useState } from "react";
import type { Feature, FeatureCollection } from "geojson";
import LocationPicker from "@/components/LocationPicker";
import {
  OBSERVATION_CATEGORIES,
  OBSERVATION_SEVERITIES,
  STATUS_LABEL,
  categoryLabel,
} from "@/lib/observations";
import type { Observation, ObservationPhoto } from "@/lib/types";
import ObservationPhotos from "./ObservationPhotos";
import { recordObservation, reviewObservation, type ObservationFormState } from "./observationActions";

const initialState: ObservationFormState = { error: null, savedId: null };

function newId(): string {
  return crypto.randomUUID();
}

function localInputValue(date: Date): string {
  const shifted = new Date(date.getTime() - date.getTimezoneOffset() * 60_000);
  return shifted.toISOString().slice(0, 16);
}

// What the operator saw on the parcel, and where (PROJECT_SPEC.md §3a;
// docs/adr/0009-observations.md). An entry here is signed by the operator.
// A system proposal is listed separately until someone accepts or rejects it.
export default function ObservationsSection({
  jobId,
  propertyId,
  observations,
  boundary,
  photos = [],
}: {
  jobId: string;
  propertyId: string | null;
  observations: Observation[];
  boundary: Feature | null;
  photos?: ObservationPhoto[];
}) {
  const findings = observations.filter((o) => o.status !== "proposed");
  const proposals = observations.filter((o) => o.status === "proposed");

  return (
    <section id="observations" className="scroll-mt-6">
      <h2 className="section-title">Observations</h2>
      {propertyId === null ? (
        <p className="meta section-body">Link a property to this job to record what you see on the parcel.</p>
      ) : (
        <>
          {findings.length === 0 ? (
            <p className="meta section-body">Nothing recorded yet.</p>
          ) : (
            <ul className="section-body list">
              {findings.map((o) => (
                <li key={o.id} className="grid grid-cols-[9rem_1fr] gap-6 py-3 text-sm">
                  <span className="numbers text-muted">{new Date(o.observed_at).toLocaleString()}</span>
                  <span>
                    <span className="font-medium text-ink">{categoryLabel(o.category)}</span>
                    {o.severity && <span className="text-muted"> · {o.severity}</span>}
                    <span className="block whitespace-pre-line text-ink">{o.description}</span>
                    <span className="fine">{STATUS_LABEL[o.status]}</span>
                    <ObservationPhotos
                      jobId={jobId}
                      observationId={o.id}
                      photos={photos.filter((p) => p.observation_id === o.id)}
                    />
                  </span>
                </li>
              ))}
            </ul>
          )}

          {proposals.length > 0 && (
            <div className="mt-6">
              <h3 className="sub-title">Proposals to review</h3>
              <p className="fine mt-1">
                Found by analysis, not yet part of the dossier or any customer report. Accepting signs
                them in your name.
              </p>
              <ul className="section-body list">
                {proposals.map((o) => (
                  <li key={o.id} className="row text-sm">
                    <span>
                      <span className="font-medium text-ink">{categoryLabel(o.category)}</span>
                      <span className="block text-ink">{o.description}</span>
                    </span>
                    <span className="flex gap-4">
                      <button
                        type="button"
                        className="text-action"
                        onClick={() => reviewObservation(jobId, o.id, "accepted")}
                      >
                        Accept
                      </button>
                      <button
                        type="button"
                        className="text-sm text-muted hover:text-ink"
                        onClick={() => reviewObservation(jobId, o.id, "rejected")}
                      >
                        Reject
                      </button>
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}

          <details className="mt-4">
            <summary className="text-action">Record an observation</summary>
            <ObservationForm
              jobId={jobId}
              propertyId={propertyId}
              observations={findings}
              boundary={boundary}
            />
          </details>
          <p className="fine mt-3">
            Earlier seasons:{" "}
            <Link href={`/properties/${propertyId}`} className="link">
              all observations on this property
            </Link>
          </p>
        </>
      )}
    </section>
  );
}

function ObservationForm({
  jobId,
  propertyId,
  observations,
  boundary,
}: {
  jobId: string;
  propertyId: string;
  observations: Observation[];
  boundary: Feature | null;
}) {
  const [state, formAction, pending] = useActionState(
    recordObservation.bind(null, jobId, propertyId),
    initialState
  );
  // A fresh device id per observation; a resend of the same form reuses it,
  // so the backend recognises it instead of storing it twice.
  const [id, setId] = useState(newId);
  const [lastSaved, setLastSaved] = useState<string | null>(null);
  const [point, setPoint] = useState<[number, number] | null>(null);
  const [seenAt, setSeenAt] = useState(() => localInputValue(new Date()));
  const [locating, setLocating] = useState(false);
  const [locationError, setLocationError] = useState<string | null>(null);

  // After a successful save, start a new observation (adjusting state during
  // render, React's pattern for resetting on a new action result).
  if (state.savedId && state.savedId !== lastSaved) {
    setLastSaved(state.savedId);
    setId(newId());
    setPoint(null);
  }

  const context = useMemo<FeatureCollection>(
    () => ({
      type: "FeatureCollection",
      features: [
        ...(boundary ? [boundary] : []),
        ...observations.map((o) => ({
          type: "Feature" as const,
          properties: { layer: "observation" },
          geometry: o.geometry as Feature["geometry"],
        })),
      ],
    }),
    [boundary, observations]
  );

  function useMyLocation() {
    if (!navigator.geolocation) {
      setLocationError("This device cannot share its location");
      return;
    }
    setLocating(true);
    setLocationError(null);
    navigator.geolocation.getCurrentPosition(
      (position) => {
        setPoint([position.coords.longitude, position.coords.latitude]);
        setLocating(false);
      },
      () => {
        setLocationError("Location not available - pick the spot on the map");
        setLocating(false);
      },
      { enableHighAccuracy: true, timeout: 15_000 }
    );
  }

  return (
    <form action={formAction} className="mt-3 max-w-2xl space-y-3">
      <input type="hidden" name="id" value={id} />
      <input type="hidden" name="lng" value={point ? point[0] : ""} />
      <input type="hidden" name="lat" value={point ? point[1] : ""} />
      <input type="hidden" name="observed_at" value={seenAt ? new Date(seenAt).toISOString() : ""} />

      <LocationPicker context={context} value={point} onPick={setPoint} />
      <p className="fine">
        {point
          ? `Spot: ${point[1].toFixed(6)}, ${point[0].toFixed(6)}`
          : "Click the map where you saw it, or use your location."}{" "}
        <button type="button" onClick={useMyLocation} className="text-action" disabled={locating}>
          {locating ? "Locating…" : "Use my location"}
        </button>
      </p>
      {locationError && <p className="note-warn">{locationError}</p>}

      <div className="flex flex-wrap gap-2">
        <select name="category" defaultValue="crop_condition" aria-label="Category" className="field">
          {OBSERVATION_CATEGORIES.map((c) => (
            <option key={c.value} value={c.value}>
              {c.label}
            </option>
          ))}
        </select>
        <select name="severity" defaultValue="" aria-label="Severity" className="field">
          <option value="">Severity (optional)</option>
          {OBSERVATION_SEVERITIES.map((s) => (
            <option key={s.value} value={s.value}>
              {s.label}
            </option>
          ))}
        </select>
        <input
          type="datetime-local"
          value={seenAt}
          onChange={(e) => setSeenAt(e.target.value)}
          aria-label="Seen at"
          className="field"
        />
      </div>
      <textarea
        key={id}
        name="description"
        rows={2}
        required
        maxLength={4000}
        placeholder="What did you see? Describe it as you would to the grower."
        className="field w-full"
      />
      <button type="submit" className="btn" disabled={pending}>
        {pending ? "Saving…" : "Save observation"}
      </button>
      {state.error && <p className="note-error">{state.error}</p>}
      {state.savedId && !state.error && <p className="fine">Saved and signed in your name.</p>}
    </form>
  );
}
