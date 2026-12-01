import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("./calendarActions", () => ({
  createCalendarFeed: vi.fn(),
  revokeCalendarFeed: vi.fn(),
}));

import CalendarSection, { describeFeed } from "./CalendarSection";

const inactive = { active: false, created_at: null, last_fetched_at: null, fetch_count: 0 };

describe("CalendarSection", () => {
  it("offers a link when there is none", () => {
    render(<CalendarSection status={inactive} />);
    expect(screen.getByRole("button", { name: "Create calendar link" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Turn off" })).toBeNull();
    expect(screen.getByRole("link", { name: /Download the dates once/ })).toHaveAttribute(
      "href",
      "/api/documents/calendar",
    );
  });

  it("shows an active link without its address, with replace and turn off", () => {
    render(
      <CalendarSection
        status={{ active: true, created_at: "2026-12-01T10:00:00Z", last_fetched_at: null, fetch_count: 0 }}
      />,
    );
    expect(screen.getByText("Link active since 1 Dec 2026 · not fetched by a calendar yet")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "New link" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Turn off" })).toBeInTheDocument();
    expect(screen.queryByRole("textbox")).toBeNull();
  });

  it("describes fetches", () => {
    const status = { active: true, created_at: "2026-12-01T10:00:00Z", last_fetched_at: "2026-12-03T08:00:00Z" };
    expect(describeFeed({ ...status, fetch_count: 1 })).toBe(
      "Link active since 1 Dec 2026 · fetched once, last on 3 Dec 2026",
    );
    expect(describeFeed({ ...status, fetch_count: 5 })).toContain("fetched 5 times");
  });
});
