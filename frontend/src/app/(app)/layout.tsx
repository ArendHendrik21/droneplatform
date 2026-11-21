import Link from "next/link";
import { redirect } from "next/navigation";
import { createClient } from "@/lib/supabase/server";
import { backendFetch } from "@/lib/backend";
import type { Me } from "@/lib/types";
import SignOutButton from "@/components/SignOutButton";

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
    <div className="min-h-screen bg-gray-50">
      <header className="border-b border-gray-200 bg-white">
        <div className="mx-auto flex max-w-5xl items-center justify-between px-6 py-4">
          <Link href="/jobs" className="font-semibold text-gray-900">
            Drone Operations Platform
          </Link>
          <nav className="flex items-center gap-4 text-sm text-gray-600">
            <Link href="/jobs" className="hover:text-gray-900">
              Jobs
            </Link>
            <Link href="/customers" className="hover:text-gray-900">
              Customers
            </Link>
            <Link href="/properties" className="hover:text-gray-900">
              Properties
            </Link>
            <Link href="/settings" className="hover:text-gray-900">
              Settings
            </Link>
          </nav>
          <div className="flex items-center gap-4 text-sm text-gray-600">
            {me && (
              <span>
                {me.organization_name} &middot; {me.email}
              </span>
            )}
            <SignOutButton />
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-5xl px-6 py-8">
        {me ? (
          children
        ) : (
          <div className="rounded-md border border-amber-300 bg-amber-50 p-4 text-sm text-amber-800">
            Your account is not yet a member of an organization. Contact an administrator to be
            added, or see backend/scripts/seed_dev_org.py for local development.
          </div>
        )}
      </main>
    </div>
  );
}
