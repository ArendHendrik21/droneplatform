import { NextResponse } from "next/server";
import { backendFetch, BackendError } from "@/lib/backend";

// First structured customer export (PROJECT_SPEC.md §14, §24), proxied
// server-side so the download link never needs the Supabase token client-side.
export async function GET(
  _request: Request,
  { params }: { params: Promise<{ flightId: string }> }
) {
  const { flightId } = await params;
  try {
    const data = await backendFetch<object>(`/api/v1/flights/${flightId}/export`);
    return new NextResponse(JSON.stringify(data, null, 2), {
      headers: {
        "Content-Type": "application/json",
        "Content-Disposition": `attachment; filename="flight-${flightId}-export.json"`,
      },
    });
  } catch (error) {
    if (error instanceof BackendError) {
      return NextResponse.json(error.body, { status: error.status });
    }
    return NextResponse.json({ detail: "Unexpected error" }, { status: 500 });
  }
}
