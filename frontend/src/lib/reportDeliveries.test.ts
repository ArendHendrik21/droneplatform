import { describe, expect, it } from "vitest";
import { deliveryPayloadFromForm, describeLinkStatus, describeOpened } from "./reportDeliveries";
import type { ReportDelivery } from "./types";

function form(fields: Record<string, string>): FormData {
  const fd = new FormData();
  for (const [k, v] of Object.entries(fields)) fd.set(k, v);
  return fd;
}

describe("deliveryPayloadFromForm", () => {
  it("builds a share-link request with its validity", () => {
    expect(
      deliveryPayloadFromForm(form({ channel: "share_link", recipient: " jansen@example.nl ", link_valid_days: "7" }))
    ).toEqual({ channel: "share_link", recipient: "jansen@example.nl", note: null, link_valid_days: 7 });
  });

  it("turns the operator's local send time into an instant", () => {
    // 10:00 local in a zone one hour ahead of UTC (getTimezoneOffset = -60).
    expect(
      deliveryPayloadFromForm(
        form({
          channel: "pdf_sent_by_operator",
          recipient: "Maatschap Jansen",
          note: "Per e-mail",
          sent_at_local: "2026-11-30T10:00",
          tz_offset_minutes: "-60",
        })
      )
    ).toEqual({
      channel: "pdf_sent_by_operator",
      recipient: "Maatschap Jansen",
      note: "Per e-mail",
      sent_at: "2026-11-30T09:00:00.000Z",
    });
  });

  it("leaves sent_at out when empty (the backend uses now) and refuses bad input", () => {
    expect(deliveryPayloadFromForm(form({ channel: "handed_over", recipient: "X" }))).toEqual({
      channel: "handed_over",
      recipient: "X",
      note: null,
    });
    expect(() => deliveryPayloadFromForm(form({ channel: "fax", recipient: "X" }))).toThrow(/how the report/);
    expect(() => deliveryPayloadFromForm(form({ channel: "handed_over", recipient: "  " }))).toThrow(/who received/);
  });
});

describe("delivery descriptions", () => {
  const base = {
    channel: "share_link",
    link_status: "active",
    link_expires_at: "2026-12-14T10:00:00Z",
    opened_at: null,
    open_count: 0,
  } as unknown as ReportDelivery;

  it("describes link state and openings, and nothing for other channels", () => {
    expect(describeLinkStatus(base)).toMatch(/^Link active until/);
    expect(describeLinkStatus({ ...base, link_status: "revoked" })).toBe("Link revoked");
    expect(describeLinkStatus({ ...base, link_status: "expired" })).toBe("Link expired");
    expect(describeOpened(base)).toBe("Not opened yet");
    expect(describeOpened({ ...base, opened_at: "2026-12-01T08:00:00Z", open_count: 3 })).toMatch(/^Opened 3 times/);
    expect(describeLinkStatus({ ...base, channel: "handed_over" })).toBeNull();
    expect(describeOpened({ ...base, channel: "handed_over" })).toBeNull();
  });
});
