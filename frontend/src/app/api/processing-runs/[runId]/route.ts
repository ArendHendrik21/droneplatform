import { NextResponse } from "next/server";
import { backendFetch, BackendError } from "@/lib/backend";
import type { ProcessingRun } from "@/lib/types";

// Same-origin proxy so client components can poll ProcessingRun status
// without ever holding the Supabase access token in browser JS
// (ARCHITECTURE.md §5).
export async function GET(
  _request: Request,
  { params }: { params: Promise<{ runId: string }> }
) {
  const { runId } = await params;
  try {
    const run = await backendFetch<ProcessingRun>(`/api/v1/processing-runs/${runId}`);
    return NextResponse.json(run);
  } catch (error) {
    if (error instanceof BackendError) {
      return NextResponse.json(error.body, { status: error.status });
    }
    return NextResponse.json({ detail: "Unexpected error" }, { status: 500 });
  }
}
