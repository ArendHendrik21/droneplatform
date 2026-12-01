"use client";

import Link from "next/link";
import { useActionState, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { REPORT_SECTIONS, REPORT_STATUS_LABEL } from "@/lib/reports";
import { REPORT_LANGUAGES, type CustomerReportSummary, type ReportLanguage } from "@/lib/types";
import { createCustomerReport, type ReportFormState } from "./reportActions";

const POLL_INTERVAL_MS = 3000;
const initialState: ReportFormState = { error: null, requestedVersion: null };

// The customer report (PROJECT_SPEC.md §15; docs/adr/0007-customer-report.md):
// a frozen, versioned view of this job for the grower. Every generation is a
// new version; earlier versions stay as they were.
export default function CustomerReportsSection({
  jobId,
  reports,
  defaultLanguage = "nl",
}: {
  jobId: string;
  reports: CustomerReportSummary[];
  // The customer's report language (docs/adr/0020-report-languages.md).
  defaultLanguage?: ReportLanguage;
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
    <section id="reports" className="scroll-mt-6">
      <h2 className="section-title">Customer report</h2>
      <p className="mt-1 text-sm text-muted">
        A report for the grower, made from this job&apos;s current data, in Dutch, English, Italian or
        German. Each report is a new version and never changes afterwards. Sections you leave out are
        named in the report.
      </p>

      {reports.length > 0 && (
        <ul className="section-body list max-w-2xl">
          {reports.map((report) => (
            <li key={report.id} className="row">
              <div>
                <p className="text-sm font-medium text-ink">
                  Version {report.version}{" "}
                  <span
                    className={`ml-1 text-xs font-normal ${
                      report.status === "failed" ? "text-danger" : report.status === "ready" ? "text-muted" : "text-warn"
                    }`}
                  >
                    {REPORT_STATUS_LABEL[report.status] ?? report.status}
                  </span>
                </p>
                <p className="text-xs text-muted">
                  {new Date(report.created_at).toLocaleString()}
                  {` · ${REPORT_LANGUAGES.find((l) => l.value === report.language)?.label ?? report.language}`}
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
                    className="text-action"
                  >
                    Preview
                  </Link>
                  <a
                    href={`/api/reports/${report.id}/pdf`}
                    className="text-action"
                  >
                    PDF
                  </a>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
      <form action={formAction} className="mt-4 max-w-2xl space-y-3">
        <fieldset>
          <legend className="sub-title">{reports.length > 0 ? "New version" : "Include in the report"}</legend>
          <ul className="mt-2 space-y-1.5">
            {REPORT_SECTIONS.map(({ key, label }) => (
              <li key={key}>
                <label className="flex items-center gap-2 text-sm text-ink">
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
                    className="mt-1 ml-6 w-80 field text-xs"
                  />
                )}
              </li>
            ))}
          </ul>
        </fieldset>
        <label className="block text-sm text-muted">
          Language
          <select name="language" defaultValue={defaultLanguage} className="mt-1 block field">
            {REPORT_LANGUAGES.map((l) => (
              <option key={l.value} value={l.value}>
                {l.label}
              </option>
            ))}
          </select>
        </label>
        <label className="block text-sm text-muted">
          Note to the grower (optional, printed as your own words)
          <textarea
            name="operator_note"
            rows={2}
            maxLength={4000}
            className="mt-1 w-full field font-normal"
          />
        </label>
        <button
          type="submit"
          disabled={pending || generating}
          className="btn"
        >
          {pending ? "Requesting…" : "Generate report"}
        </button>
        {state.error && <p className="text-sm text-danger">{state.error}</p>}
      </form>

    </section>
  );
}
