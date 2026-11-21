"use client";

import { useActionState } from "react";
import { formInitialValues, zoneCity } from "@/lib/applicationRecords";
import type { ApplicationRecord } from "@/lib/types";
import {
  createApplicationRecord,
  updateApplicationRecord,
  type RecordFormState,
} from "./applicationRecordActions";

const INITIAL_STATE: RecordFormState = { error: null, notes: [], saved: false };

const INPUT = "w-full rounded-md border border-gray-300 px-2 py-1.5 text-sm";

function Field({
  name,
  label,
  initial,
  hint,
  type = "text",
  inputMode,
  placeholder,
}: {
  name: string;
  label: string;
  initial: string;
  hint?: string;
  type?: string;
  inputMode?: "decimal";
  placeholder?: string;
}) {
  return (
    <label className="block text-xs text-gray-600">
      {label}
      <input
        name={`f_${name}`}
        defaultValue={initial}
        type={type}
        inputMode={inputMode}
        placeholder={placeholder}
        className={`mt-0.5 ${INPUT}`}
      />
      <input type="hidden" name={`orig_${name}`} value={initial} />
      {hint && <span className="mt-0.5 block text-[11px] text-gray-400">{hint}</span>}
    </label>
  );
}

function UnitSelect({
  name,
  label,
  initial,
  options,
}: {
  name: string;
  label: string;
  initial: string;
  options: string[];
}) {
  return (
    <label className="block text-xs text-gray-600">
      {label}
      <select name={`f_${name}`} defaultValue={initial} className={`mt-0.5 ${INPUT}`}>
        <option value="">-</option>
        {options.map((option) => (
          <option key={option} value={option}>
            {option}
          </option>
        ))}
      </select>
      <input type="hidden" name={`orig_${name}`} value={initial} />
    </label>
  );
}

// One form for both a new record and editing an existing one. Field order
// follows Annex A of Regulation (EU) 2023/564.
export default function ApplicationRecordForm({
  jobId,
  record,
  hasApplicationFlights,
  organizationTimeZone,
}: {
  jobId: string;
  record: ApplicationRecord | null;
  hasApplicationFlights: boolean;
  organizationTimeZone: string;
}) {
  // An existing record keeps the zone it was made in; a new one gets the
  // organization's.
  const timeZone = record?.time_zone ?? organizationTimeZone;
  const action = record
    ? updateApplicationRecord.bind(null, jobId, record.id)
    : createApplicationRecord.bind(null, jobId);
  const [state, formAction, isPending] = useActionState(action, INITIAL_STATE);
  const v = formInitialValues(record, timeZone);

  return (
    <form action={formAction} className="space-y-3">
      <input type="hidden" name="time_zone" value={timeZone} />
      {!record && hasApplicationFlights && (
        <label className="flex items-center gap-2 text-sm text-gray-700">
          <input type="checkbox" name="prefill_from_flights" defaultChecked />
          Fill in what the flights in this job can supply (date, start time, area, quantity, equipment)
        </label>
      )}

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
        <Field name="product_name" label="Product name" initial={v.product_name} />
        <Field
          name="authorisation_number"
          label="Authorisation number"
          initial={v.authorisation_number}
          hint="From the product label (e.g. Ctgb number)"
        />
        <Field name="application_date" label="Date" type="date" initial={v.application_date} />
        <Field
          name="started_at"
          label={`Start time (${zoneCity(timeZone)})`}
          type="datetime-local"
          initial={v.started_at}
          hint="Required if the label states it"
        />
        <Field name="dose_value" label="Dose per hectare" inputMode="decimal" initial={v.dose_value} />
        <UnitSelect name="dose_unit" label="Dose unit" initial={v.dose_unit} options={["L/ha", "kg/ha"]} />
        <Field
          name="parcel_reference"
          label="Parcel reference"
          initial={v.parcel_reference}
          hint={
            record
              ? "Official parcel (IACS) identifier"
              : "Official parcel (IACS) identifier - left empty, the property's is used"
          }
        />
        <Field
          name="area_treated_ha"
          label="Area treated (ha)"
          inputMode="decimal"
          initial={v.area_treated_ha}
        />
        <Field name="crop_name" label="Crop" initial={v.crop_name} />
        <Field name="crop_eppo_code" label="EPPO code" initial={v.crop_eppo_code} placeholder="e.g. TRZAW" />
        <Field
          name="growth_stage_bbch"
          label="Growth stage (BBCH)"
          initial={v.growth_stage_bbch}
          placeholder="e.g. 31 or 61-65"
          hint="Required if the label states it"
        />
        <Field name="equipment" label="Equipment" initial={v.equipment} />
        <Field
          name="quantity_applied_value"
          label="Quantity applied"
          inputMode="decimal"
          initial={v.quantity_applied_value}
        />
        <UnitSelect
          name="quantity_applied_unit"
          label="Quantity unit"
          initial={v.quantity_applied_unit}
          options={["L", "kg"]}
        />
        <Field
          name="applicator_name"
          label="Applicator"
          initial={v.applicator_name}
          hint="Internal only - not in the customer copy"
        />
      </div>

      <div className="flex items-center gap-3">
        <button
          type="submit"
          disabled={isPending}
          className="rounded-md bg-gray-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
        >
          {isPending ? "Saving..." : record ? "Save changes" : "Add record"}
        </button>
        {state.saved && <span className="text-sm text-green-700">Saved</span>}
        {state.error && <span className="text-sm text-red-600">{state.error}</span>}
      </div>
      {state.notes.length > 0 && (
        <ul className="list-disc pl-5 text-xs text-amber-700">
          {state.notes.map((note) => (
            <li key={note}>{note}</li>
          ))}
        </ul>
      )}
    </form>
  );
}
