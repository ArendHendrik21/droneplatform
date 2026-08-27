import { createBrowserClient } from "@supabase/ssr";

// Browser client: used only for login/session/token refresh
// (ARCHITECTURE.md §5 "Frontend/Supabase boundary"). Business data never goes
// through this client - only through the FastAPI backend.
export function createClient() {
  return createBrowserClient(
    process.env.NEXT_PUBLIC_SUPABASE_URL!,
    process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY!
  );
}
