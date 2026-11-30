import { NextResponse } from "next/server";
import { backendFetchRaw, BackendError } from "@/lib/backend";

// A stored document (docs/adr/0012-documents.md), proxied server-side so the
// download never needs the Supabase token in the browser. The backend checks
// the file against its SHA-256 before serving it.
export async function GET(_request: Request, { params }: { params: Promise<{ documentId: string }> }) {
  const { documentId } = await params;
  try {
    const response = await backendFetchRaw(`/api/v1/documents/${documentId}/file`);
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
