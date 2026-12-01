import { NextResponse } from "next/server";
import { backendFetchRaw, BackendError } from "@/lib/backend";

// An observation photo (docs/adr/0016-observation-photos.md), proxied
// server-side; the backend checks it against its SHA-256 first.
export async function GET(_request: Request, { params }: { params: Promise<{ photoId: string }> }) {
  const { photoId } = await params;
  try {
    const response = await backendFetchRaw(`/api/v1/observation-photos/${photoId}/file`);
    return new NextResponse(await response.arrayBuffer(), {
      headers: {
        "Content-Type": response.headers.get("Content-Type") ?? "application/octet-stream",
        "Content-Disposition": response.headers.get("Content-Disposition") ?? "inline",
        "Cache-Control": "private, max-age=3600",
      },
    });
  } catch (error) {
    if (error instanceof BackendError) {
      return NextResponse.json(error.body, { status: error.status });
    }
    return NextResponse.json({ detail: "Unexpected error" }, { status: 500 });
  }
}
