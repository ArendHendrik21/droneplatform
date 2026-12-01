"use client";

import { useActionState } from "react";
import { uploadFlight, type UploadState } from "./actions";

const initialState: UploadState = { error: null, warnings: [] };

export default function UploadForm({ jobId }: { jobId: string }) {
  const boundAction = uploadFlight.bind(null, jobId);
  const [state, formAction, pending] = useActionState(boundAction, initialState);

  return (
    <form action={formAction} className="flex flex-col gap-2 sm:flex-row sm:items-center">
      <input
        type="file"
        name="file"
        accept=".kml,.kmz,.xlsx"
        multiple
        required
        className="text-sm text-ink file:mr-3 file:rounded-md file:border-0 file:bg-stone-100 file:px-3 file:py-2 file:text-sm"
      />
      <button
        type="submit"
        disabled={pending}
        className="btn"
      >
        {pending ? "Uploading..." : "Upload files"}
      </button>

      {state.error && <p className="whitespace-pre-line text-sm text-danger">{state.error}</p>}
      {state.warnings.map((w) => (
        <p key={w} className="text-sm text-warn">
          {w}
        </p>
      ))}
    </form>
  );
}
