import "server-only";
import { createClient } from "@/lib/supabase/server";

// Server-only helper for calling the FastAPI backend. Every business-data
// request goes through this - the frontend never talks to PostgreSQL/Storage
// directly, and the Supabase JWT never reaches client-side JS
// (ARCHITECTURE.md §5, §19).
export class BackendError extends Error {
  constructor(
    public status: number,
    public body: unknown
  ) {
    super(`Backend request failed with status ${status}`);
  }
}

export async function backendFetch<T>(
  path: string,
  init: RequestInit = {}
): Promise<T> {
  const supabase = await createClient();
  const {
    data: { session },
  } = await supabase.auth.getSession();

  if (!session) {
    throw new BackendError(401, { detail: "Not authenticated" });
  }

  const baseUrl = process.env.BACKEND_API_URL!;
  const response = await fetch(`${baseUrl}${path}`, {
    ...init,
    headers: {
      ...(init.headers ?? {}),
      Authorization: `Bearer ${session.access_token}`,
    },
    cache: "no-store",
  });

  if (!response.ok) {
    let body: unknown;
    try {
      body = await response.json();
    } catch {
      body = null;
    }
    throw new BackendError(response.status, body);
  }

  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}
