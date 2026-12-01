import { NextResponse } from "next/server";
import { backendFetchRaw, BackendError } from "@/lib/backend";

// End dates of the organization's permits, certificates and insurance as an
// iCalendar file (docs/adr/0017-expiry-calendar.md), downloaded with the
// operator's own sign-in; there is no public feed URL.
export async function GET() {
  try {
    const response = await backendFetchRaw("/api/v1/documents/calendar.ics");
    return new NextResponse(await response.text(), {
      headers: {
        "Content-Type": response.headers.get("Content-Type") ?? "text/calendar; charset=utf-8",
        "Content-Disposition":
          response.headers.get("Content-Disposition") ?? 'attachment; filename="document-expiry.ics"',
      },
    });
  } catch (error) {
    if (error instanceof BackendError) {
      return NextResponse.json(error.body, { status: error.status });
    }
    return NextResponse.json({ detail: "Unexpected error" }, { status: 500 });
  }
}
