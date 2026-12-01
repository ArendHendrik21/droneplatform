import { NextResponse } from "next/server";
import { backendFetchRaw, BackendError } from "@/lib/backend";

// The organization export (docs/adr/0019-organization-export.md). The backend
// checks the archive against its SHA-256 before serving it.
export async function GET(_request: Request, { params }: { params: Promise<{ exportId: string }> }) {
  const { exportId } = await params;
  try {
    const response = await backendFetchRaw(`/api/v1/organization/exports/${exportId}/file`);
    return new NextResponse(await response.arrayBuffer(), {
      headers: {
        "Content-Type": "application/zip",
        "Content-Disposition": response.headers.get("Content-Disposition") ?? 'attachment; filename="export.zip"',
        "X-Content-SHA256": response.headers.get("X-Content-SHA256") ?? "",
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
