import { NextResponse } from "next/server";
import { backendFetchRaw, BackendError } from "@/lib/backend";

// The invoice PDF (docs/adr/0010-quotes-invoices.md), proxied server-side so
// the download never needs the Supabase token in the browser.
export async function GET(_request: Request, { params }: { params: Promise<{ invoiceId: string }> }) {
  const { invoiceId } = await params;
  try {
    const response = await backendFetchRaw(`/api/v1/invoices/${invoiceId}/pdf`);
    return new NextResponse(await response.arrayBuffer(), {
      headers: {
        "Content-Type": "application/pdf",
        "Content-Disposition": response.headers.get("Content-Disposition") ?? 'attachment; filename="document.pdf"',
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
