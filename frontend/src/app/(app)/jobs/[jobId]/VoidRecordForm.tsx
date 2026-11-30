"use client";

import { useActionState } from "react";
import { voidApplicationRecord, type RecordFormState } from "./applicationRecordActions";

const INITIAL_STATE: RecordFormState = { error: null, notes: [], saved: false };

// Records are voided, never deleted (docs/adr/0005-application-record.md §4):
// the record stays visible with its reason and leaves the customer copy.
export default function VoidRecordForm({ jobId, recordId }: { jobId: string; recordId: string }) {
  const [state, formAction, isPending] = useActionState(
    voidApplicationRecord.bind(null, jobId, recordId),
    INITIAL_STATE
  );
  return (
    <form action={formAction} className="flex flex-wrap items-center gap-2">
      <input
        name="reason"
        placeholder="Reason, e.g. entered twice"
        className="min-w-64 flex-1 rounded-md border border-gray-300 px-2 py-1.5 text-sm"
      />
      <button
        type="submit"
        disabled={isPending}
        className="rounded-md border border-red-300 px-3 py-1.5 text-sm font-medium text-red-700 disabled:opacity-50"
      >
        {isPending ? "Voiding..." : "Void record"}
      </button>
      {state.error && <span className="text-sm text-red-600">{state.error}</span>}
    </form>
  );
}
