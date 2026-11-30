"use client";

import { useActionState } from "react";
import { EU_TIME_ZONES } from "@/lib/timeZones";
import { updateTimeZone, type SettingsState } from "./actions";

const INITIAL: SettingsState = { error: null, saved: false };

export default function TimeZoneForm({ current }: { current: string }) {
  const [state, formAction, isPending] = useActionState(updateTimeZone, INITIAL);
  const options = EU_TIME_ZONES.includes(current) ? EU_TIME_ZONES : [current, ...EU_TIME_ZONES];
  return (
    <form action={formAction} className="flex flex-wrap items-center gap-2">
      <select
        name="time_zone"
        defaultValue={current}
        className="field"
        aria-label="Time zone"
      >
        {options.map((zone) => (
          <option key={zone} value={zone}>
            {zone}
          </option>
        ))}
      </select>
      <button
        type="submit"
        disabled={isPending}
        className="btn"
      >
        {isPending ? "Saving…" : "Save"}
      </button>
      {state.error && <p className="w-full text-sm text-danger">{state.error}</p>}
      {state.saved && <p className="w-full text-sm text-green-700">Saved</p>}
    </form>
  );
}
