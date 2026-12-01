"use client";

import { useActionState, useState } from "react";
import { formatDay } from "@/lib/dates";
import type { CalendarFeedStatus } from "@/lib/types";
import { createCalendarFeed, revokeCalendarFeed, type CalendarFormState } from "./calendarActions";

const initialState: CalendarFormState = { error: null, url: null };

export function describeFeed(status: CalendarFeedStatus): string {
  if (!status.active || !status.created_at) return "";
  const since = `Link active since ${formatDay(status.created_at)}`;
  if (status.fetch_count === 0 || !status.last_fetched_at) return `${since} · not fetched by a calendar yet`;
  const times = status.fetch_count === 1 ? "once" : `${status.fetch_count} times`;
  return `${since} · fetched ${times}, last on ${formatDay(status.last_fetched_at)}`;
}

// A calendar subscription link for the end dates above
// (docs/adr/0017-expiry-calendar.md): the calendar app checks it by itself.
export default function CalendarSection({ status }: { status: CalendarFeedStatus }) {
  const [state, formAction, pending] = useActionState(createCalendarFeed, initialState);
  const [copied, setCopied] = useState(false);
  const webcal = state.url?.replace(/^https?:\/\//, "webcal://");

  return (
    <section className="max-w-xl">
      <h2 className="section-title">Reminders in your calendar</h2>
      <p className="mt-1 text-sm text-muted">
        A link your calendar app checks by itself. It shows the last valid day of each permit, registration, certificate
        and insurance above, with reminders 30 and 7 days before. Google Calendar can take a day or more to pick up a
        change; Apple Calendar and Outlook let you set how often they check.
      </p>

      {state.url ? (
        <div className="mt-3 text-sm text-ink">
          <p className="font-medium">Copy this link now. It is not shown again.</p>
          <div className="mt-2 flex gap-2">
            <input
              readOnly
              value={state.url}
              aria-label="Calendar link"
              onFocus={(e) => e.target.select()}
              className="field flex-1 py-1 font-mono text-xs"
            />
            <button
              type="button"
              onClick={async () => {
                await navigator.clipboard.writeText(state.url!);
                setCopied(true);
              }}
              className="text-action"
            >
              {copied ? "Copied" : "Copy"}
            </button>
          </div>
          <p className="mt-2 text-muted">
            Google Calendar: Other calendars, +, From URL, then paste. Apple Calendar or Outlook:{" "}
            <a href={webcal} className="link">
              open in your calendar app
            </a>
            . Anyone with the link sees these dates, so keep it to yourself.
          </p>
        </div>
      ) : (
        status.active && <p className="mt-3 text-sm text-ink">{describeFeed(status)}</p>
      )}

      {state.error && <p className="mt-2 text-sm text-danger">{state.error}</p>}

      <div className="mt-3 flex flex-wrap items-baseline gap-4 text-sm">
        <form action={formAction}>
          <button type="submit" disabled={pending} className={status.active ? "text-action" : "btn"}>
            {status.active ? "New link" : "Create calendar link"}
          </button>
        </form>
        {status.active && (
          <button type="button" onClick={() => revokeCalendarFeed()} className="text-action">
            Turn off
          </button>
        )}
        <a href="/api/documents/calendar" className="link text-muted">
          Download the dates once instead (.ics)
        </a>
      </div>
      {status.active && !state.url && (
        <p className="mt-1 text-xs text-muted">A new link stops the current one from working.</p>
      )}
    </section>
  );
}
