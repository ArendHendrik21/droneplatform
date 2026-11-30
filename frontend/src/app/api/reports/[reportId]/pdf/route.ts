import { NextResponse } from "next/server";
import { backendFetchRaw, BackendError } from "@/lib/backend";

// The customer report PDF (docs/adr/0007-customer-report.md), proxied
// server-side so the download link never needs the Supabase token
// client-side. Bytes and file name pass through unchanged; the SHA-256 the
// backend stored travels along so a copy can be checked later.
export async function GET(_request: Request, { params }: { params: Promise<{ reportId: string }> }) {
  const { reportId } = await params;
  try {
    const response = await backendFetchRaw(`/api/v1/reports/${reportId}/pdf`);
    const headers: Record<string, string> = {
      "Content-Type": "application/pdf",
      "Content-Disposition":
        response.headers.get("Content-Disposition") ?? `attachment; filename="behandelrapport-${reportId}.pdf"`,
    };
    const digest = response.headers.get("X-Content-SHA256");
    if (digest) headers["X-Content-SHA256"] = digest;
    return new NextResponse(await response.arrayBuffer(), { headers });
  } catch (error) {
    if (error instanceof BackendError) {
      return NextResponse.json(error.body, { status: error.status });
    }
    return NextResponse.json({ detail: "Unexpected error" }, { status: 500 });
  }
}
