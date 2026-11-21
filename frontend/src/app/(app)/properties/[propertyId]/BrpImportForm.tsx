"use client";

import { useActionState } from "react";
import { importBoundaryFromBrp, type BrpImportState } from "./actions";

const INITIAL: BrpImportState = { error: null, saved: false };

// Netherlands only: the registered crop parcel (BRP Gewaspercelen, RVO via
// PDOK) at a point becomes the next boundary version.
export default function BrpImportForm({ propertyId }: { propertyId: string }) {
  const [state, formAction, pending] = useActionState(importBoundaryFromBrp.bind(null, propertyId), INITIAL);
  return (
    <form action={formAction} className="mt-2 flex flex-wrap items-center gap-2">
      <input
        name="coordinates"
        placeholder="52.548, 5.735"
        aria-label="Point inside the parcel (latitude, longitude)"
        className="w-56 rounded-md border border-gray-300 px-3 py-2 text-sm"
      />
      <button
        type="submit"
        disabled={pending}
        className="rounded-md border border-gray-300 px-4 py-2 text-sm font-medium text-gray-700 disabled:opacity-50"
      >
        {pending ? "Looking up..." : "Take from BRP"}
      </button>
      {state.error && <p className="w-full text-sm text-red-700">{state.error}</p>}
      {state.saved && <p className="w-full text-sm text-green-700">Boundary taken from the BRP</p>}
    </form>
  );
}
