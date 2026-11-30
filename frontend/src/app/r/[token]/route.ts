import { NextResponse } from "next/server";

// A customer opening a report share link (docs/adr/0008-report-delivery.md).
// No login: the backend resolves the token to one delivery of one report
// version, refuses expired or revoked links, and records every opening.
// The grower reads Dutch, so the error pages are Dutch.

const PAGE_STYLE =
  "font-family:system-ui,sans-serif;max-width:32rem;margin:15vh auto;padding:0 1rem;color:#1f2933;line-height:1.5";

function message(status: number, title: string, body: string) {
  const html = `<!doctype html><html lang="nl"><head><meta charset="utf-8"><meta name="robots" content="noindex">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>${title}</title></head>
<body style="${PAGE_STYLE}"><h1 style="font-size:1.25rem">${title}</h1><p>${body}</p></body></html>`;
  return new NextResponse(html, {
    status,
    headers: {
      "Content-Type": "text/html; charset=utf-8",
      "Cache-Control": "no-store",
      "X-Robots-Tag": "noindex, nofollow",
    },
  });
}

export async function GET(_request: Request, { params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  let response: Response;
  try {
    response = await fetch(
      `${process.env.BACKEND_API_URL}/api/v1/public/report-links/${encodeURIComponent(token)}`,
      { cache: "no-store" }
    );
  } catch {
    return message(503, "Rapport tijdelijk niet beschikbaar", "Probeer het later nog eens.");
  }

  if (response.status === 410) {
    return message(
      410,
      "Deze link werkt niet meer",
      "De link is verlopen of ingetrokken. Vraag de uitvoerder om een nieuwe link."
    );
  }
  if (!response.ok) {
    return message(404, "Link niet gevonden", "Controleer of u de volledige link hebt gebruikt.");
  }

  return new NextResponse(await response.arrayBuffer(), {
    headers: {
      "Content-Type": "application/pdf",
      "Content-Disposition": response.headers.get("Content-Disposition") ?? 'inline; filename="behandelrapport.pdf"',
      "Cache-Control": "no-store",
      "X-Robots-Tag": "noindex, nofollow",
      "Referrer-Policy": "no-referrer",
    },
  });
}
