"use client";

import { useActionState } from "react";
import { attachRow, type AttachRowState } from "./actions";

const initialState: AttachRowState = { error: null };

export interface FlightOption {
  id: string;
  label: string;
}

export default function AttachRowForm({
  jobId,
  sourceFileId,
  rowIndex,
  options,
}: {
  jobId: string;
  sourceFileId: string;
  rowIndex: number;
  options: FlightOption[];
}) {
  const boundAction = attachRow.bind(null, jobId, sourceFileId, rowIndex);
  const [state, formAction, pending] = useActionState(boundAction, initialState);

  if (options.length === 0) {
    return <p className="text-sm text-muted">No flights in this job to attach this row to yet.</p>;
  }

  return (
    <form action={formAction} className="flex flex-col gap-2 sm:flex-row sm:items-center">
      <select
        name="flight_id"
        required
        defaultValue=""
        className="field"
      >
        <option value="" disabled>
          Choose a flight...
        </option>
        {options.map((option) => (
          <option key={option.id} value={option.id}>
            {option.label}
          </option>
        ))}
      </select>
      <button
        type="submit"
        disabled={pending}
        className="btn"
      >
        {pending ? "Attaching..." : "Attach to this flight"}
      </button>
      {state.error && <p className="text-sm text-danger">{state.error}</p>}
    </form>
  );
}
