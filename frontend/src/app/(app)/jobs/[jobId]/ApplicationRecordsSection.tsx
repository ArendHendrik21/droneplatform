import {
  describeField,
  describeOrigin,
  formatHectares,
  formatLocalStart,
} from "@/lib/applicationRecords";
import type { ApplicationRecord } from "@/lib/types";
import ApplicationRecordForm from "./ApplicationRecordForm";
import VoidRecordForm from "./VoidRecordForm";

// The job's treatment records (PROJECT_SPEC.md §13a, Regulation (EU) 2023/564).
// Shows completeness only - never whether a treatment was legal (ADR 0005 §7).

function displayValue(record: ApplicationRecord, field: string): string | null {
  switch (field) {
    case "area_treated_m2":
      return formatHectares(record.area_treated_m2);
    case "started_at":
      return formatLocalStart(record.started_at, record.time_zone);
    case "dose_value":
      return record.dose_value === null ? null : `${record.dose_value} ${record.dose_unit ?? "(unit missing)"}`;
    case "quantity_applied_value":
      return record.quantity_applied_value === null
        ? null
        : `${record.quantity_applied_value} ${record.quantity_applied_unit ?? "(unit missing)"}`;
    default: {
      const value = record[field as keyof ApplicationRecord];
      return value === null || value === undefined ? null : String(value);
    }
  }
}

const SHOWN_FIELDS = [
  "product_name",
  "authorisation_number",
  "application_date",
  "started_at",
  "dose_value",
  "parcel_reference",
  "area_treated_m2",
  "crop_name",
  "crop_eppo_code",
  "growth_stage_bbch",
  "equipment",
  "quantity_applied_value",
  "applicator_name",
];

function RecordCard({
  jobId,
  record,
  organizationTimeZone,
}: {
  jobId: string;
  record: ApplicationRecord;
  organizationTimeZone: string;
}) {
  const voided = record.voided_at !== null;
  const missing = record.missing_fields.filter((f) => f !== "dose_unit" || !record.missing_fields.includes("dose_value"));
  return (
    <li className={`space-y-3 py-4 ${voided ? "opacity-70" : ""}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className={`text-sm font-medium ${voided ? "text-faint line-through" : "text-ink"}`}>
          {record.product_name ?? "Product not entered"}
          {record.application_date ? ` · ${record.application_date}` : ""}
        </p>
        {voided ? (
          <span className="text-xs text-muted">
            Voided: {record.void_reason}
          </span>
        ) : missing.length > 0 ? (
          <span className="text-xs text-warn">
            {missing.length} required field{missing.length === 1 ? "" : "s"} empty
          </span>
        ) : (
          <span className="text-xs text-muted">
            All required fields filled
          </span>
        )}
      </div>

      <dl className="grid grid-cols-1 gap-x-6 gap-y-1 text-sm sm:grid-cols-2">
        {SHOWN_FIELDS.map((field) => {
          const value = displayValue(record, field);
          const origin = describeOrigin(record, field);
          return (
            <div key={field} className="flex items-baseline justify-between gap-3">
              <dt className="text-muted">{describeField(field)}</dt>
              <dd className={value === null ? "italic text-faint" : "text-right text-ink"}>
                {value ?? "Not entered"}
                {value !== null && origin && <span className="ml-1.5 text-[11px] text-faint">({origin})</span>}
              </dd>
            </div>
          );
        })}
      </dl>

      {!voided && missing.length > 0 && (
        <p className="text-xs text-warn">Still empty: {missing.map(describeField).join(", ")}.</p>
      )}
      {!voided && record.check_label_fields.length > 0 && (
        <p className="text-xs text-muted">
          Check the product label: {record.check_label_fields.map(describeField).join(" and ")}{" "}
          {record.check_label_fields.length === 1 ? "is" : "are"} required only if the label states{" "}
          {record.check_label_fields.length === 1 ? "it" : "them"}.
        </p>
      )}

      {!voided && (
        <details>
          <summary className="text-action">Edit or void</summary>
          <div className="mt-3 space-y-4">
            <ApplicationRecordForm
              jobId={jobId}
              record={record}
              hasApplicationFlights={false}
              organizationTimeZone={organizationTimeZone}
            />
            <VoidRecordForm jobId={jobId} recordId={record.id} />
          </div>
        </details>
      )}
    </li>
  );
}

export default function ApplicationRecordsSection({
  jobId,
  records,
  applicationFlightCount,
  organizationTimeZone,
}: {
  jobId: string;
  records: ApplicationRecord[];
  applicationFlightCount: number;
  organizationTimeZone: string;
}) {
  const activeCount = records.filter((r) => r.voided_at === null).length;
  return (
    <section id="application-records" className="scroll-mt-6">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="section-title">Application records</h2>
        {activeCount > 0 && (
          <div className="flex gap-3 text-sm">
            <a
              href={`/api/jobs/${jobId}/application-records/export?format=csv`}
              className="font-medium link"
            >
              Customer copy (CSV)
            </a>
            <a
              href={`/api/jobs/${jobId}/application-records/export?format=json`}
              className="font-medium link"
            >
              Customer copy (JSON)
            </a>
          </div>
        )}
      </div>
      <p className="mt-1 text-sm text-muted">
        The treatment record per product use (EU Regulation 2023/564): one record per product and date.
        Values taken from flight data are marked; everything else is entered here. The customer copy
        leaves out voided records and the applicator&apos;s name.
      </p>

      {records.length > 0 && (
        <ul className="mt-3 list">
          {records.map((record) => (
            <RecordCard
              key={record.id}
              jobId={jobId}
              record={record}
              organizationTimeZone={organizationTimeZone}
            />
          ))}
        </ul>
      )}

      <details className="mt-4" open={records.length === 0}>
        <summary className="text-action">New application record</summary>
        <div className="mt-3">
          <ApplicationRecordForm
            jobId={jobId}
            record={null}
            hasApplicationFlights={applicationFlightCount > 0}
            organizationTimeZone={organizationTimeZone}
          />
        </div>
      </details>
    </section>
  );
}
