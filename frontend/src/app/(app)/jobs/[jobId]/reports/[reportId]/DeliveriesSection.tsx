"use client";

import { useActionState, useState } from "react";
import { DELIVERY_CHANNELS, describeLinkStatus, describeOpened } from "@/lib/reportDeliveries";
import type { ReportDelivery, ReportDeliveryChannel } from "@/lib/types";
import { recordReportDelivery, revokeReportLink, type DeliveryFormState } from "./deliveryActions";

const initialState: DeliveryFormState = { error: null, linkUrl: null, recorded: false };

// Delivery of this report version (PROJECT_SPEC.md §15;
// docs/adr/0008-report-delivery.md): every delivery is recorded and stays.
export default function DeliveriesSection({
  jobId,
  reportId,
  deliveries,
}: {
  jobId: string;
  reportId: string;
  deliveries: ReportDelivery[];
}) {
  const [state, formAction, pending] = useActionState(
    recordReportDelivery.bind(null, jobId, reportId),
    initialState
  );
  const [channel, setChannel] = useState<ReportDeliveryChannel>("share_link");
  const [offset, setOffset] = useState(0);
  const [copied, setCopied] = useState(false);
  const hint = DELIVERY_CHANNELS.find((c) => c.value === channel)?.hint;

  return (
    <section className="mt-6">
      <h2 className="text-sm font-semibold text-gray-900">Delivery to the customer</h2>
      <p className="mt-1 text-sm text-gray-500">
        Record each time this version reaches the customer. Records cannot be changed afterwards; a
        share link can be revoked.
      </p>

      <form action={formAction} className="mt-3 space-y-3 rounded-md border border-gray-200 bg-white p-4">
        <div className="flex flex-wrap gap-2">
          <select
            name="channel"
            value={channel}
            onChange={(e) => setChannel(e.target.value as ReportDeliveryChannel)}
            className="rounded-md border border-gray-300 px-3 py-2 text-sm"
          >
            {DELIVERY_CHANNELS.map((c) => (
              <option key={c.value} value={c.value}>
                {c.label}
              </option>
            ))}
          </select>
          <input
            name="recipient"
            required
            maxLength={320}
            placeholder="Recipient (name or e-mail)"
            className="flex-1 rounded-md border border-gray-300 px-3 py-2 text-sm"
          />
          {channel === "share_link" ? (
            <label className="flex items-center gap-2 text-sm text-gray-700">
              valid for
              <select
                name="link_valid_days"
                defaultValue="14"
                className="rounded-md border border-gray-300 px-2 py-2 text-sm"
              >
                {[3, 7, 14, 30].map((d) => (
                  <option key={d} value={d}>
                    {d} days
                  </option>
                ))}
              </select>
            </label>
          ) : (
            <>
              <input
                type="datetime-local"
                name="sent_at_local"
                aria-label="Sent at (leave empty for now)"
                onChange={(e) =>
                  setOffset(e.target.value ? new Date(e.target.value).getTimezoneOffset() : 0)
                }
                className="rounded-md border border-gray-300 px-3 py-2 text-sm"
              />
              <input type="hidden" name="tz_offset_minutes" value={offset} />
            </>
          )}
        </div>
        <input
          name="note"
          maxLength={1000}
          placeholder="Note (internal, optional)"
          className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm"
        />
        {hint && <p className="text-xs text-gray-500">{hint}</p>}
        <button
          type="submit"
          disabled={pending}
          className="rounded-md bg-gray-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
        >
          {channel === "share_link" ? "Create link" : "Record delivery"}
        </button>
        {state.error && <p className="text-sm text-red-700">{state.error}</p>}
        {state.linkUrl && (
          <div className="rounded-md bg-green-50 p-3 text-sm text-green-900">
            <p className="font-medium">Link created. Copy it now - it is not shown again.</p>
            <div className="mt-2 flex gap-2">
              <input
                readOnly
                value={state.linkUrl}
                aria-label="Share link"
                onFocus={(e) => e.target.select()}
                className="flex-1 rounded-md border border-green-200 bg-white px-2 py-1 font-mono text-xs"
              />
              <button
                type="button"
                onClick={async () => {
                  await navigator.clipboard.writeText(state.linkUrl!);
                  setCopied(true);
                }}
                className="rounded-md border border-green-300 px-3 py-1 text-xs font-medium"
              >
                {copied ? "Copied" : "Copy"}
              </button>
            </div>
          </div>
        )}
      </form>

      {deliveries.length > 0 && (
        <ul className="mt-3 divide-y divide-gray-200 rounded-md border border-gray-200 bg-white">
          {deliveries.map((d) => (
            <li key={d.id} className="flex items-center justify-between px-4 py-3">
              <div>
                <p className="text-sm font-medium text-gray-900">
                  {d.recipient}{" "}
                  <span className="text-xs font-normal text-gray-500">
                    · {DELIVERY_CHANNELS.find((c) => c.value === d.channel)?.label ?? d.channel} ·{" "}
                    {new Date(d.sent_at).toLocaleString()}
                  </span>
                </p>
                <p className="text-xs text-gray-500">
                  {[describeLinkStatus(d), describeOpened(d), d.note].filter(Boolean).join(" · ")}
                </p>
              </div>
              {d.link_status === "active" && (
                <button
                  type="button"
                  onClick={() => revokeReportLink(jobId, reportId, d.id)}
                  className="text-sm font-medium text-red-700 hover:text-red-900"
                >
                  Revoke link
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
