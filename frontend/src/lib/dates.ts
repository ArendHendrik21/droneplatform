// "2026-05-12" -> "12 May 2026". Date-only strings are calendar days, not
// instants: formatted as UTC so no time zone can move them a day.
export function formatDay(isoDate: string): string {
  const [year, month, day] = isoDate.slice(0, 10).split("-").map(Number);
  return new Date(Date.UTC(year, month - 1, day)).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });
}
