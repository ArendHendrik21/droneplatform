"use client";

import { useState, useTransition } from "react";
import { applyFlightBoundaryToProperty } from "./actions";

export default function UsePropertyBoundaryButton({
  flightId,
  propertyId,
  propertyName,
}: {
  flightId: string;
  propertyId: string;
  propertyName: string | null;
}) {
  const [isPending, startTransition] = useTransition();
  const [done, setDone] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function handleClick() {
    setError(null);
    startTransition(async () => {
      try {
        await applyFlightBoundaryToProperty(flightId, propertyId);
        setDone(true);
      } catch {
        setError("Could not update the property boundary.");
      }
    });
  }

  return (
    <div className="flex items-center gap-2">
      <button
        type="button"
        onClick={handleClick}
        disabled={isPending || done}
        className="rounded-md border border-gray-300 px-3 py-1.5 text-xs font-medium text-gray-700 disabled:opacity-50"
      >
        {done
          ? "Property boundary updated"
          : isPending
            ? "Saving..."
            : `Use this flight's boundary for ${propertyName ?? "this property"}`}
      </button>
      {error && <p className="text-xs text-red-600">{error}</p>}
    </div>
  );
}
