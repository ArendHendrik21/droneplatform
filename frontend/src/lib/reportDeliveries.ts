import type { ReportDelivery, ReportDeliveryChannel } from "@/lib/types";

// Report delivery (docs/adr/0008-report-delivery.md): recording that a
// report version reached the customer, and how.

export const DELIVERY_CHANNELS: { value: ReportDeliveryChannel; label: string; hint: string }[] = [
  {
    value: "share_link",
    label: "Share link",
    hint: "Creates a link you send yourself (e-mail, WhatsApp). It expires and can be revoked; each opening is recorded.",
  },
  {
    value: "pdf_sent_by_operator",
    label: "PDF sent by me",
    hint: "You e-mailed or sent the PDF yourself. Records when and to whom.",
  },
  {
    value: "handed_over",
    label: "Handed over",
    hint: "Printed or shown in person. Records when and to whom.",
  },
];

export interface DeliveryPayload {
  channel: ReportDeliveryChannel;
  recipient: string;
  note: string | null;
  sent_at?: string;
  link_valid_days?: number;
}

function isChannel(value: string): value is ReportDeliveryChannel {
  return DELIVERY_CHANNELS.some((c) => c.value === value);
}

// "sent_at_local" comes from a datetime-local input (no zone): it is the
// operator's own clock, so it is read in the browser-supplied offset field
// "tz_offset_minutes" (Date#getTimezoneOffset) and sent as an ISO instant.
export function deliveryPayloadFromForm(formData: FormData): DeliveryPayload {
  const channel = String(formData.get("channel") ?? "");
  if (!isChannel(channel)) throw new Error("Choose how the report was delivered");
  const recipient = String(formData.get("recipient") ?? "").trim();
  if (!recipient) throw new Error("Enter who received the report");
  const note = String(formData.get("note") ?? "").trim() || null;

  if (channel === "share_link") {
    const days = Number(formData.get("link_valid_days") ?? 14);
    return { channel, recipient, note, link_valid_days: Number.isFinite(days) ? days : 14 };
  }

  const local = String(formData.get("sent_at_local") ?? "").trim();
  if (!local) return { channel, recipient, note };
  const offset = Number(formData.get("tz_offset_minutes") ?? 0);
  const [date, time] = local.split("T");
  const [y, m, d] = date.split("-").map(Number);
  const [hh, mm] = time.split(":").map(Number);
  const utc = Date.UTC(y, m - 1, d, hh, mm) + offset * 60_000;
  return { channel, recipient, note, sent_at: new Date(utc).toISOString() };
}

export function describeLinkStatus(delivery: ReportDelivery): string | null {
  if (delivery.channel !== "share_link") return null;
  if (delivery.link_status === "revoked") return "Link revoked";
  if (delivery.link_status === "expired") return "Link expired";
  return `Link active until ${new Date(delivery.link_expires_at!).toLocaleDateString()}`;
}

export function describeOpened(delivery: ReportDelivery): string | null {
  if (delivery.channel !== "share_link") return null;
  if (!delivery.opened_at) return "Not opened yet";
  const times = delivery.open_count === 1 ? "once" : `${delivery.open_count} times`;
  return `Opened ${times}, first ${new Date(delivery.opened_at).toLocaleString()}`;
}
