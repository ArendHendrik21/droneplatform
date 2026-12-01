import { NextResponse } from "next/server";
import { backendFetchRaw, BackendError } from "@/lib/backend";

// An original flight source file, unchanged (docs/adr/0018-job-dossier.md).
// The backend checks it against its SHA-256 before serving it.
export async function GET(_request: Request, { params }: { params: Promise<{ sourceFileId: string }> }) {
  const { sourceFileId } = await params;
  try {
    const response = await backendFetchRaw(`/api/v1/flight-source-files/${sourceFileId}/file`);
    return new NextResponse(await response.arrayBuffer(), {
      headers: {
        "Content-Type": response.headers.get("Content-Type") ?? "application/octet-stream",
        "Content-Disposition": response.headers.get("Content-Disposition") ?? "attachment",
        "X-Content-SHA256": response.headers.get("X-Content-SHA256") ?? "",
      },
    });
  } catch (error) {
    if (error instanceof BackendError) {
      return NextResponse.json(error.body, { status: error.status });
    }
    return NextResponse.json({ detail: "Unexpected error" }, { status: 500 });
  }
}
