import { describe, expect, it } from "vitest";
import { formatDay } from "./dates";

describe("formatDay", () => {
  it("formats a calendar day without shifting it by time zone", () => {
    expect(formatDay("2026-05-12")).toBe("12 May 2026");
    expect(formatDay("2026-01-01T00:00:00Z")).toBe("1 Jan 2026");
  });
});
