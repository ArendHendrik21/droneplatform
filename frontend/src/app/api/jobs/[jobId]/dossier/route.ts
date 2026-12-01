import { NextResponse } from "next/server";
import { backendFetchRaw, BackendError } from "@/lib/backend";

// The complete job dossier as a ZIP (docs/adr/0018-job-dossier.md).
export async function GET(_request: Request, { params }: { params: Promise<{ jobId: string }> }) {
  const { jobId } = await params;
  try {
    const response = await backendFetchRaw(`/api/v1/jobs/${jobId}/dossier.zip`);
    return new NextResponse(await response.arrayBuffer(), {
      headers: {
        "Content-Type": "application/zip",
        "Content-Disposition": response.headers.get("Content-Disposition") ?? 'attachment; filename="dossier.zip"',
        "Cache-Control": "no-store",
      },
    });
  } catch (error) {
    if (error instanceof BackendError) {
      return NextResponse.json(error.body, { status: error.status });
    }
    return NextResponse.json({ detail: "Unexpected error" }, { status: 500 });
  }
}
