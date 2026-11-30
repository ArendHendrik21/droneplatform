"use client";

import { useActionState } from "react";
import { updateUasRegistration, type SettingsState } from "./actions";

const INITIAL: SettingsState = { error: null, saved: false };

export default function UasRegistrationForm({ current }: { current: string | null }) {
  const [state, formAction, isPending] = useActionState(updateUasRegistration, INITIAL);
  return (
    <form action={formAction} className="flex flex-wrap items-center gap-2">
      <input
        name="uas_registration_country"
        defaultValue={current ?? ""}
        maxLength={2}
        placeholder="IT"
        aria-label="Country of UAS operator registration"
        className="field w-20 uppercase"
      />
      <button type="submit" disabled={isPending} className="btn">
        {isPending ? "Saving…" : "Save"}
      </button>
      {state.error && <p className="w-full text-sm text-danger">{state.error}</p>}
      {state.saved && <p className="w-full text-sm text-green-700">Saved</p>}
    </form>
  );
}
