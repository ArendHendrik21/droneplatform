import { NextResponse } from "next/server";
import { backendFetchRaw, BackendError } from "@/lib/backend";

// The customer's copy of the application records (Article 4 of Regulation
// (EU) 2023/564; docs/adr/0005-application-record.md §5), proxied server-side
// so the download link never needs the Supabase token client-side. The
// backend already leaves out voided records and the applicator's name; this
// route passes the body through unchanged.
export async function GET(request: Request, { params }: { params: Promise<{ jobId: string }> }) {
  const { jobId } = await params;
  const format = new URL(request.url).searchParams.get("format") === "csv" ? "csv" : "json";
  try {
    const response = await backendFetchRaw(
      `/api/v1/jobs/${jobId}/application-records/export?format=${format}`
    );
    return new NextResponse(await response.text(), {
      headers: {
        "Content-Type": format === "csv" ? "text/csv; charset=utf-8" : "application/json",
        "Content-Disposition": `attachment; filename="application-records-${jobId}.${format}"`,
      },
    });
  } catch (error) {
    if (error instanceof BackendError) {
      return NextResponse.json(error.body, { status: error.status });
    }
    return NextResponse.json({ detail: "Unexpected error" }, { status: 500 });
  }
}
