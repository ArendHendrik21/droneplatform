import { createServerClient } from "@supabase/ssr";
import { NextResponse, type NextRequest } from "next/server";

// /r/<token>: a customer opening a report share link - no account
// (docs/adr/0008-report-delivery.md). /cal/<token>/: a calendar app fetching
// a subscription link (docs/adr/0017-expiry-calendar.md). The backend checks
// the token in both cases.
const PUBLIC_PATHS = ["/login", "/r/", "/cal/"];

// Refreshes the Supabase session cookie on every request and gates access to
// everything except the login page. Authorization for actual business data
// still happens entirely server-side in FastAPI (ARCHITECTURE.md §19) - this
// only protects frontend routes from being rendered while logged out.
export async function updateSession(request: NextRequest) {
  let response = NextResponse.next({ request });

  const supabase = createServerClient(
    process.env.NEXT_PUBLIC_SUPABASE_URL!,
    process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY!,
    {
      cookies: {
        getAll() {
          return request.cookies.getAll();
        },
        setAll(cookiesToSet) {
          cookiesToSet.forEach(({ name, value }) => request.cookies.set(name, value));
          response = NextResponse.next({ request });
          cookiesToSet.forEach(({ name, value, options }) =>
            response.cookies.set(name, value, options)
          );
        },
      },
    }
  );

  const {
    data: { user },
  } = await supabase.auth.getUser();

  const isPublicPath = PUBLIC_PATHS.some((path) => request.nextUrl.pathname.startsWith(path));

  if (!user && !isPublicPath) {
    const loginUrl = request.nextUrl.clone();
    loginUrl.pathname = "/login";
    return NextResponse.redirect(loginUrl);
  }

  return response;
}
