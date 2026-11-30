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
    <li className={`space-y-3 px-4 py-3 ${voided ? "bg-gray-50" : ""}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className={`text-sm font-medium ${voided ? "text-gray-400 line-through" : "text-gray-900"}`}>
          {record.product_name ?? "Product not entered"}
          {record.application_date ? ` · ${record.application_date}` : ""}
        </p>
        {voided ? (
          <span className="rounded-full bg-gray-200 px-2 py-0.5 text-xs font-medium text-gray-700">
            Voided: {record.void_reason}
          </span>
        ) : missing.length > 0 ? (
          <span className="rounded-full bg-amber-50 px-2 py-0.5 text-xs font-medium text-amber-700">
            {missing.length} required field{missing.length === 1 ? "" : "s"} empty
          </span>
        ) : (
          <span className="rounded-full bg-green-50 px-2 py-0.5 text-xs font-medium text-green-700">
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
              <dt className="text-gray-500">{describeField(field)}</dt>
              <dd className={value === null ? "italic text-gray-400" : "text-right text-gray-900"}>
                {value ?? "Not entered"}
                {value !== null && origin && <span className="ml-1.5 text-[11px] text-gray-400">({origin})</span>}
              </dd>
            </div>
          );
        })}
      </dl>

      {!voided && missing.length > 0 && (
        <p className="text-xs text-amber-700">Still empty: {missing.map(describeField).join(", ")}.</p>
      )}
      {!voided && record.check_label_fields.length > 0 && (
        <p className="text-xs text-gray-500">
          Check the product label: {record.check_label_fields.map(describeField).join(" and ")}{" "}
          {record.check_label_fields.length === 1 ? "is" : "are"} required only if the label states{" "}
          {record.check_label_fields.length === 1 ? "it" : "them"}.
        </p>
      )}

      {!voided && (
        <details className="rounded-md border border-gray-200 p-3">
          <summary className="cursor-pointer text-sm font-medium text-gray-700">Edit or void</summary>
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
    <section>
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-sm font-semibold text-gray-900">Application records</h2>
        {activeCount > 0 && (
          <div className="flex gap-3 text-sm">
            <a
              href={`/api/jobs/${jobId}/application-records/export?format=csv`}
              className="font-medium text-blue-700 hover:text-blue-900"
            >
              Customer copy (CSV)
            </a>
            <a
              href={`/api/jobs/${jobId}/application-records/export?format=json`}
              className="font-medium text-blue-700 hover:text-blue-900"
            >
              Customer copy (JSON)
            </a>
          </div>
        )}
      </div>
      <p className="mt-1 text-sm text-gray-500">
        The treatment record per product use (EU Regulation 2023/564): one record per product and date.
        Values taken from flight data are marked; everything else is entered here. The customer copy
        leaves out voided records and the applicator&apos;s name.
      </p>

      {records.length > 0 && (
        <ul className="mt-3 divide-y divide-gray-200 rounded-md border border-gray-200 bg-white">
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

      <details className="mt-3 rounded-md border border-gray-200 bg-white p-3" open={records.length === 0}>
        <summary className="cursor-pointer text-sm font-medium text-gray-700">New application record</summary>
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
