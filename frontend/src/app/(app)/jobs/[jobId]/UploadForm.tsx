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
        accept=".kml,.kmz"
        required
        className="text-sm text-gray-700 file:mr-3 file:rounded-md file:border-0 file:bg-gray-100 file:px-3 file:py-2 file:text-sm"
      />
      <button
        type="submit"
        disabled={pending}
        className="rounded-md bg-gray-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
      >
        {pending ? "Uploading..." : "Upload flight source"}
      </button>

      {state.error && <p className="text-sm text-red-600">{state.error}</p>}
      {state.warnings.map((w) => (
        <p key={w} className="text-sm text-amber-700">
          {w}
        </p>
      ))}
    </form>
  );
}
