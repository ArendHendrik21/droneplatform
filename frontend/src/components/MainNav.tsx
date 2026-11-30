"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const ITEMS = [
  { href: "/jobs", label: "Jobs" },
  { href: "/customers", label: "Customers" },
  { href: "/properties", label: "Properties" },
  { href: "/settings", label: "Settings" },
];

// Text links; the section you are in is underlined. Flight pages belong to jobs.
export default function MainNav() {
  const pathname = usePathname();
  const active = (href: string) =>
    pathname.startsWith(href) || (href === "/jobs" && pathname.startsWith("/flights"));
  return (
    <nav className="flex items-center gap-6 whitespace-nowrap text-sm">
      {ITEMS.map((item) => (
        <Link
          key={item.href}
          href={item.href}
          aria-current={active(item.href) ? "page" : undefined}
          className={
            active(item.href)
              ? "font-medium text-ink underline decoration-ink decoration-1 underline-offset-[6px]"
              : "text-muted hover:text-ink"
          }
        >
          {item.label}
        </Link>
      ))}
    </nav>
  );
}
