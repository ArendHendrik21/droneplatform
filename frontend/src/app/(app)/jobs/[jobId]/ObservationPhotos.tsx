"use client";

import { useActionState, useEffect, useRef } from "react";
import type { ObservationPhoto } from "@/lib/types";
import { type PhotoFormState, uploadObservationPhoto, withdrawObservationPhoto } from "./photoActions";

const initial: PhotoFormState = { error: null };

export function formatDistance(m: number): string {
  return m >= 1000 ? `${(m / 1000).toFixed(1)} km` : `${Math.round(m)} m`;
}

// EXIF time carries no zone: show it as written in the photo.
export function formatTaken(value: string): string {
  const [day, time] = value.split("T");
  const [y, mo, d] = day.split("-").map(Number);
  const month = new Date(Date.UTC(y, mo - 1, d)).toLocaleString("en-GB", { month: "short", timeZone: "UTC" });
  return `${d} ${month} ${y}, ${time.slice(0, 5)}`;
}

function Withdraw({ jobId, photo }: { jobId: string; photo: ObservationPhoto }) {
  const [state, action, pending] = useActionState(
    withdrawObservationPhoto.bind(null, jobId, photo.id),
    initial,
  );
  return (
    <details>
      <summary className="text-action text-xs">Withdraw</summary>
      <form action={action} className="mt-1 flex gap-2">
        <input name="reason" required placeholder="Why?" aria-label="Reason" className="field w-40" />
        <button type="submit" className="btn" disabled={pending}>
          Withdraw
        </button>
        {state.error && <p className="note-error">{state.error}</p>}
      </form>
    </details>
  );
}

// Photos of one observation (docs/adr/0016-observation-photos.md): the
// image as uploaded, its EXIF time and how far from the spot it was taken.
// The spot is never moved to the photo's position.
export default function ObservationPhotos({
  jobId,
  observationId,
  photos,
}: {
  jobId: string;
  observationId: string;
  photos: ObservationPhoto[];
}) {
  const [state, action, pending] = useActionState(
    uploadObservationPhoto.bind(null, jobId, observationId),
    initial,
  );
  const form = useRef<HTMLFormElement>(null);
  useEffect(() => {
    if (state.done && !state.error) form.current?.reset();
  }, [state.done, state.error]);

  return (
    <div className="mt-2">
      {photos.length > 0 && (
        <ul className="flex flex-wrap gap-4">
          {photos.map((photo) => (
            <li key={photo.id} className="w-40">
              <a href={`/api/observation-photos/${photo.id}/file`} target="_blank" rel="noreferrer">
                {/* eslint-disable-next-line @next/next/no-img-element -- private, proxied file */}
                <img
                  src={`/api/observation-photos/${photo.id}/file`}
                  alt={photo.caption ?? photo.original_filename}
                  className="h-28 w-40 rounded object-cover"
                  loading="lazy"
                />
              </a>
              {photo.caption && <p className="mt-1 text-xs text-ink">{photo.caption}</p>}
              <p className="text-xs text-muted">
                {photo.taken_at ? formatTaken(photo.taken_at) : "No time in photo"}
              </p>
              {photo.distance_to_observation_m !== null ? (
                <p className={photo.far_from_spot ? "text-xs text-warn" : "text-xs text-muted"}>
                  Taken {formatDistance(photo.distance_to_observation_m)} from the spot
                </p>
              ) : (
                <p className="text-xs text-muted">No position in photo</p>
              )}
              <Withdraw jobId={jobId} photo={photo} />
            </li>
          ))}
        </ul>
      )}
      <details className="mt-2">
        <summary className="text-action text-xs">Add photo</summary>
        <form ref={form} action={action} className="mt-2 flex flex-wrap items-center gap-2">
          <input
            type="file"
            name="file"
            accept="image/jpeg,image/png,image/webp"
            capture="environment"
            multiple
            required
            aria-label="Photo"
            className="text-sm"
          />
          <input
            name="caption"
            maxLength={300}
            placeholder="Caption (optional)"
            aria-label="Caption"
            className="field w-56"
          />
          <button type="submit" className="btn" disabled={pending}>
            {pending ? "Uploading…" : "Upload"}
          </button>
          {state.error && <p className="note-error w-full whitespace-pre-line">{state.error}</p>}
        </form>
      </details>
    </div>
  );
}
