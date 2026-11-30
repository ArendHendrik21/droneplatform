"use client";

import Link from "next/link";
import { useActionState, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { REPORT_SECTIONS, REPORT_STATUS_LABEL } from "@/lib/reports";
import type { CustomerReportSummary } from "@/lib/types";
import { createCustomerReport, type ReportFormState } from "./reportActions";

const POLL_INTERVAL_MS = 3000;
const initialState: ReportFormState = { error: null, requestedVersion: null };

// The customer report (PROJECT_SPEC.md §15; docs/adr/0007-customer-report.md):
// a frozen, versioned view of this job for the grower. Every generation is a
// new version; earlier versions stay as they were.
export default function CustomerReportsSection({
  jobId,
  reports,
}: {
  jobId: string;
  reports: CustomerReportSummary[];
}) {
  const router = useRouter();
  const [state, formAction, pending] = useActionState(createCustomerReport.bind(null, jobId), initialState);
  const [included, setIncluded] = useState<Record<string, boolean>>(
    Object.fromEntries(REPORT_SECTIONS.map(({ key }) => [key, true]))
  );
  const generating = reports.some((r) => r.status === "generating");

  // While a version is being generated, re-read the list until it is done.
  useEffect(() => {
    if (!generating) return;
    const timer = setInterval(() => router.refresh(), POLL_INTERVAL_MS);
    return () => clearInterval(timer);
  }, [generating, router]);

  return (
    <section>
      <h2 className="text-sm font-semibold text-gray-900">Customer report</h2>
      <p className="mt-1 text-sm text-gray-500">
        A report for the grower, in Dutch, made from this job&apos;s current data. Each report is a
        new version and never changes afterwards. Sections you leave out are named in the report.
      </p>

      <form action={formAction} className="mt-3 max-w-2xl space-y-3 rounded-md border border-gray-200 bg-white p-4">
        <fieldset>
          <legend className="text-xs font-semibold text-gray-700">Include in the report</legend>
          <ul className="mt-2 space-y-2">
            {REPORT_SECTIONS.map(({ key, label }) => (
              <li key={key}>
                <label className="flex items-center gap-2 text-sm text-gray-900">
                  <input
                    type="checkbox"
                    name={`include_${key}`}
                    checked={included[key]}
                    onChange={(e) => setIncluded({ ...included, [key]: e.target.checked })}
                  />
                  {label}
                </label>
                {!included[key] && (
                  <input
                    name={`reason_${key}`}
                    maxLength={500}
                    placeholder="Why left out (internal, not printed)"
                    className="mt-1 ml-6 w-80 rounded-md border border-gray-300 px-2 py-1 text-xs"
                  />
                )}
              </li>
            ))}
          </ul>
        </fieldset>
        <label className="block text-xs font-semibold text-gray-700">
          Note to the grower (optional, printed as your own words)
          <textarea
            name="operator_note"
            rows={2}
            maxLength={4000}
            className="mt-1 w-full rounded-md border border-gray-300 px-3 py-2 text-sm font-normal"
          />
        </label>
        <button
          type="submit"
          disabled={pending || generating}
          className="rounded-md bg-gray-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
        >
          {pending ? "Requesting…" : "Generate report"}
        </button>
        {state.error && <p className="text-sm text-red-700">{state.error}</p>}
      </form>

      {reports.length > 0 && (
        <ul className="mt-3 max-w-2xl divide-y divide-gray-200 rounded-md border border-gray-200 bg-white">
          {reports.map((report) => (
            <li key={report.id} className="flex items-center justify-between px-4 py-3">
              <div>
                <p className="text-sm font-medium text-gray-900">
                  Version {report.version}{" "}
                  <span
                    className={`ml-1 rounded px-1.5 py-0.5 text-xs font-medium ${
                      report.status === "ready"
                        ? "bg-green-50 text-green-700"
                        : report.status === "failed"
                          ? "bg-red-50 text-red-700"
                          : "bg-gray-100 text-gray-700"
                    }`}
                  >
                    {REPORT_STATUS_LABEL[report.status] ?? report.status}
                  </span>
                </p>
                <p className="text-xs text-gray-500">
                  {new Date(report.created_at).toLocaleString()}
                  {report.excluded_sections.length > 0 &&
                    ` · left out: ${report.excluded_sections
                      .map((e) => REPORT_SECTIONS.find((s) => s.key === e.section)?.label ?? e.section)
                      .join(", ")}`}
                  {report.status === "failed" && report.error?.message && ` · ${report.error.message}`}
                </p>
              </div>
              {report.status === "ready" && (
                <div className="flex gap-4">
                  <Link
                    href={`/jobs/${jobId}/reports/${report.id}`}
                    className="text-sm font-medium text-blue-700 hover:text-blue-900"
                  >
                    Preview
                  </Link>
                  <a
                    href={`/api/reports/${report.id}/pdf`}
                    className="text-sm font-medium text-blue-700 hover:text-blue-900"
                  >
                    PDF
                  </a>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
