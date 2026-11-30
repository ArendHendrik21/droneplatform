import { describe, expect, it } from "vitest";
import { formatBytes, validity } from "./documents";

describe("validity", () => {
  const today = "2026-11-30";
  it("marks expired, expiring within 30 days, not yet valid, and otherwise nothing", () => {
    expect(validity({ valid_from: null, valid_until: "2026-11-29" }, today)).toBe("expired");
    expect(validity({ valid_from: null, valid_until: "2026-11-30" }, today)).toBe("expiring");
    expect(validity({ valid_from: null, valid_until: "2026-12-30" }, today)).toBe("expiring");
    expect(validity({ valid_from: null, valid_until: "2026-12-31" }, today)).toBeNull();
    expect(validity({ valid_from: "2026-12-01", valid_until: null }, today)).toBe("not_yet");
    expect(validity({ valid_from: null, valid_until: null }, today)).toBeNull();
  });
});

describe("formatBytes", () => {
  it("rounds to a readable unit", () => {
    expect(formatBytes(512)).toBe("512 B");
    expect(formatBytes(120_000)).toBe("117 KB");
    expect(formatBytes(3_500_000)).toBe("3,3 MB");
  });
});
