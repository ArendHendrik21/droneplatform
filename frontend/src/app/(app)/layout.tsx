import Link from "next/link";
import { redirect } from "next/navigation";
import { createClient } from "@/lib/supabase/server";
import { backendFetch } from "@/lib/backend";
import type { Me } from "@/lib/types";
import SignOutButton from "@/components/SignOutButton";
import MainNav from "@/components/MainNav";

export default async function AppLayout({ children }: { children: React.ReactNode }) {
  const supabase = await createClient();
  const {
    data: { user },
  } = await supabase.auth.getUser();

  if (!user) {
    redirect("/login");
  }

  let me: Me | null = null;
  try {
    me = await backendFetch<Me>("/api/v1/me");
  } catch {
    // The backend independently authorizes every request (ARCHITECTURE.md §19);
    // if it rejects this user (e.g. no organization membership yet), show a
    // clear state instead of a broken page.
  }

  return (
    <div className="min-h-screen bg-white">
      <header className="border-b border-rule">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-x-10 gap-y-3 px-6 py-4">
          <Link href="/jobs" className="font-semibold text-ink">
            Drone Operations Platform
          </Link>
          <div className="order-last -my-1 w-full overflow-x-auto py-2 sm:order-none sm:w-auto sm:flex-1">
            <MainNav />
          </div>
          <div className="flex items-center gap-4 text-sm text-muted">
            {me && (
              <span className="hidden md:inline">
                {me.organization_name} &middot; {me.email}
              </span>
            )}
            <SignOutButton />
          </div>
        </div>
      </header>

      <main className="mx-auto w-full max-w-5xl px-6 py-10">
        {me ? (
          children
        ) : (
          <p className="note-warn text-sm">
            Your account is not yet a member of an organization. Contact an administrator to be
            added, or see backend/scripts/seed_dev_org.py for local development.
          </p>
        )}
      </main>
    </div>
  );
}
