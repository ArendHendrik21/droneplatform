"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { formatDay } from "@/lib/dates";
import {
  dayRange,
  formatLiters,
  headline,
  OPEN_POINT_ANCHOR,
} from "@/lib/intake";
import {
  formatArea,
  formatPercentage,
  STATUS_EXPLANATION,
} from "@/lib/parcelCoverage";
import type { IntakeSummary, ParcelCoverageStatus } from "@/lib/types";

const FILE_STATUS: Record<string, string> = {
  pending: "Waiting",
  running: "Reading",
  succeeded: "Read",
  failed: "Could not be read",
  duplicate: "Already uploaded",
};

// The first minute after an upload (docs/adr/0014-intake-summary.md): what
// was read, what it covers, what the dossier still lacks, and where to go
// next. Real numbers only; a value that is not in the files stays absent.
export default function IntakeView({
  summary,
  jobId,
  jobReference,
  propertyName,
  refused,
}: {
  summary: IntakeSummary;
  jobId: string;
  jobReference: string;
  propertyName: string | null;
  refused: string[];
}) {
  const router = useRouter();
  useEffect(() => {
    if (summary.done) return;
    const timer = setTimeout(() => router.refresh(), 2000);
    return () => clearTimeout(timer);
  }, [summary, router]);

  const { flights, coverage } = summary;
  const days = dayRange(flights.first_day, flights.last_day, formatDay);
  const types = [
    flights.application && `${flights.application} application`,
    flights.reconnaissance && `${flights.reconnaissance} reconnaissance`,
    flights.other && `${flights.other} other`,
  ].filter(Boolean);
  const failed = summary.files.filter((f) => f.status === "failed");

  return (
    <div className="page max-w-3xl">
      <p className="meta">
        <Link href={`/jobs/${jobId}`} className="link">
          {jobReference}
        </Link>
      </p>
      <h1 className="mt-2 text-2xl font-semibold text-ink">
        {headline(summary)}
      </h1>

      {summary.done && flights.count > 0 && (
        <div className="mt-4 space-y-1 text-sm text-ink">
          <p>
            {[
              days && `${days}${flights.days_from_file_names ? "*" : ""}`,
              flights.aircraft.join(", ") || null,
              types.join(", "),
            ]
              .filter(Boolean)
              .join(" · ")}
          </p>
          {coverage.status === "ok" ? (
            <p>
              {propertyName ?? "Parcel"}: {formatArea(coverage.covered_m2)} of{" "}
              {formatArea(coverage.parcel_area_m2)} covered (
              {formatPercentage(coverage.coverage_percentage)})
            </p>
          ) : (
            <p className="text-warn">
              {
                STATUS_EXPLANATION[
                  coverage.status as Exclude<ParcelCoverageStatus, "ok">
                ]
              }
            </p>
          )}
          {flights.products.length > 0 && (
            <p>Product: {flights.products.join(", ")}</p>
          )}
          {flights.volume_liters !== null && (
            <p>
              {formatLiters(flights.volume_liters)} applied
              {flights.flights_without_volume > 0 &&
                ` (${flights.flights_without_volume} flight${flights.flights_without_volume === 1 ? "" : "s"} without a volume)`}
            </p>
          )}
          {flights.days_from_file_names && (
            <p className="fine">
              * Date taken from the file names; the files themselves carry no
              time.
            </p>
          )}
        </div>
      )}

      {(failed.length > 0 || refused.length > 0) && (
        <section className="mt-8">
          <h2 className="section-title">Not read</h2>
          <ul className="section-body list">
            {refused.map((line) => (
              <li key={line} className="row">
                <span className="text-sm text-warn">{line}</span>
              </li>
            ))}
            {failed.map((f) => (
              <li key={f.id} className="row">
                <span className="text-sm text-ink">{f.original_filename}</span>
                <span className="text-sm text-warn">
                  {f.message ?? "Could not be read"}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {summary.done && summary.open_points.length > 0 && (
        <section className="mt-8">
          <h2 className="section-title">Still open in this dossier</h2>
          <ul className="section-body list">
            {summary.open_points.map((point) => (
              <li key={point.code} className="row items-start">
                <Link
                  href={`/jobs/${jobId}#${OPEN_POINT_ANCHOR[point.code] ?? "completion"}`}
                  className="link text-sm"
                >
                  {point.label}
                </Link>
                <span className="max-w-md text-right text-sm text-muted">
                  {point.text}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {!summary.done && (
        <ul className="mt-6 space-y-1">
          {summary.files.map((f) => (
            <li key={f.id} className="flex justify-between gap-6 text-sm">
              <span className="text-ink">{f.original_filename}</span>
              <span
                className={f.status === "failed" ? "text-warn" : "text-muted"}
              >
                {FILE_STATUS[f.status] ?? f.status}
              </span>
            </li>
          ))}
        </ul>
      )}

      {summary.done && (
        <p className="mt-8">
          <Link href={`/jobs/${jobId}`} className="btn">
            Go to the job
          </Link>
        </p>
      )}
    </div>
  );
}
