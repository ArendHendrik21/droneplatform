// A calendar app fetching a subscription link (docs/adr/0017-expiry-calendar.md).
// No login: the backend resolves the token, refuses revoked links and counts
// the fetch. Calendar apps read the status code, not a page, so errors are
// plain text.
export async function GET(_request: Request, { params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  let response: Response;
  try {
    response = await fetch(`${process.env.BACKEND_API_URL}/api/v1/public/calendar-feeds/${encodeURIComponent(token)}`, {
      cache: "no-store",
    });
  } catch {
    return new Response("Calendar temporarily unavailable", { status: 503 });
  }
  if (response.status === 410) return new Response("This calendar link has been turned off", { status: 410 });
  if (!response.ok) return new Response("Calendar not found", { status: 404 });
  return new Response(await response.text(), {
    headers: {
      "Content-Type": "text/calendar; charset=utf-8",
      "Cache-Control": "no-store",
      "X-Robots-Tag": "noindex, nofollow",
      "Referrer-Policy": "no-referrer",
    },
  });
}
