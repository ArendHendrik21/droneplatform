"use client";

import { useActionState, useEffect } from "react";
import { useRouter } from "next/navigation";
import { formatBytes } from "@/lib/documents";
import type { OrganizationExport } from "@/lib/types";
import { requestOrganizationExport, type ExportFormState } from "./exportActions";

const initialState: ExportFormState = { error: null };

export function describeExport(e: OrganizationExport): string {
  const when = new Date(e.created_at).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" });
  if (e.status === "pending") return `${when} · being prepared`;
  if (e.status === "failed") return `${when} · failed${e.error ? ` (${e.error})` : ""}`;
  const parts = [when];
  if (e.summary) {
    parts.push(`${e.summary.jobs} ${e.summary.jobs === 1 ? "job" : "jobs"}, ${e.summary.files} files`);
  }
  if (e.size_bytes !== null) parts.push(formatBytes(e.size_bytes));
  return parts.join(" · ");
}

const REASON: Record<string, string> = {
  "stored file does not match its recorded checksum": "not matching the recorded checksum",
};

// Grouped by reason: one export can leave out many files for the same cause.
export function describeLeftOut(files: { reason: string }[]): string {
  const counts = new Map<string, number>();
  for (const f of files) counts.set(f.reason, (counts.get(f.reason) ?? 0) + 1);
  const parts = [...counts].map(([reason, n]) => `${n} ${n === 1 ? "file" : "files"} ${REASON[reason] ?? reason}`);
  return `Not included: ${parts.join("; ")}. The manifest in the archive names each one.`;
}

// Everything the organization holds in one archive (PROJECT_SPEC.md §22;
// docs/adr/0019-organization-export.md).
export default function ExportSection({ exports }: { exports: OrganizationExport[] }) {
  const [state, formAction, pending] = useActionState(requestOrganizationExport, initialState);
  const router = useRouter();
  const preparing = exports.some((e) => e.status === "pending");

  useEffect(() => {
    if (!preparing) return;
    const timer = setInterval(() => router.refresh(), 5000);
    return () => clearInterval(timer);
  }, [preparing, router]);

  return (
    <section className="max-w-xl">
      <h2 className="section-title">Export all data</h2>
      <p className="mt-1 text-sm text-muted">
        One archive with every job dossier, customers, properties, documents, observations and the complete audit log,
        in open formats (JSON, GeoJSON, CSV and the original files). Use it as a backup or to move to another system.
        Preparing it can take a few minutes.
      </p>
      <form action={formAction} className="mt-3">
        <button type="submit" disabled={pending || preparing} className="btn">
          {preparing ? "Being prepared" : "Prepare export"}
        </button>
      </form>
      {state.error && <p className="mt-2 text-sm text-danger">{state.error}</p>}
      {exports.length > 0 && (
        <ul className="list mt-3">
          {exports.map((e) => (
            <li key={e.id} className="row">
              <div className="min-w-0">
                {e.status === "ready" ? (
                  <a href={`/api/organization/exports/${e.id}/file`} className="link">
                    {describeExport(e)}
                  </a>
                ) : (
                  <p className="text-sm text-ink">{describeExport(e)}</p>
                )}
                {e.summary && e.summary.files_left_out.length > 0 && (
                  <p className="fine text-warn">{describeLeftOut(e.summary.files_left_out)}</p>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
