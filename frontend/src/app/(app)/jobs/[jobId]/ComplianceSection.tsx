"use client";

import { useActionState } from "react";
import { formatDay } from "@/lib/dates";
import type { ComplianceChecklist, ComplianceItem, WorkType } from "@/lib/types";
import { type ComplianceFormState, recordComplianceStatement, setComplianceInputs } from "./complianceActions";

const initial: ComplianceFormState = { error: null };

export const WORK_TYPE_LABEL: Record<WorkType, string> = {
  reconnaissance: "Reconnaissance or mapping (nothing released)",
  spreading: "Spreading seed or granular fertiliser",
  spraying_ppp: "Spraying plant protection products",
  spraying_other: "Spraying other liquids (e.g. foliar fertiliser)",
};

const STATE_TEXT: Record<ComplianceItem["state"], string> = {
  open: "Not verified",
  verified: "Verified",
  not_applicable: "Not applicable",
  source_changed: "Source changed since verified",
};

function Inputs({ jobId, propertyId, checklist }: { jobId: string; propertyId: string | null; checklist: ComplianceChecklist }) {
  const [state, action, pending] = useActionState(setComplianceInputs.bind(null, jobId, propertyId), initial);
  return (
    <form action={action} className="flex flex-wrap items-end gap-3">
      <label className="text-xs text-muted">
        Where the land is
        <select
          name="location_code"
          defaultValue={checklist.location_code ?? ""}
          disabled={!propertyId}
          className="field mt-1 block"
        >
          <option value="">Choose…</option>
          {Object.entries(checklist.locations).map(([code, label]) => (
            <option key={code} value={code}>
              {label}
            </option>
          ))}
        </select>
      </label>
      <label className="text-xs text-muted">
        Kind of work
        <select name="work_type" defaultValue={checklist.work_type ?? ""} className="field mt-1 block">
          <option value="">Choose…</option>
          {checklist.work_types.map((type) => (
            <option key={type} value={type}>
              {WORK_TYPE_LABEL[type]}
            </option>
          ))}
        </select>
      </label>
      <button type="submit" className="btn" disabled={pending}>
        Save
      </button>
      {state.error && <p className="note-error w-full">{state.error}</p>}
    </form>
  );
}

function Verify({ jobId, item }: { jobId: string; item: ComplianceItem }) {
  const [state, action, pending] = useActionState(
    recordComplianceStatement.bind(null, jobId, item.rule_id, "verified"),
    initial
  );
  return (
    <details>
      <summary className="text-action">Mark verified</summary>
      <form action={action} className="mt-2 flex flex-wrap items-end gap-2">
        {item.candidate_documents.length > 0 && (
          <label className="text-xs text-muted">
            Evidence
            <select name="document_id" defaultValue="" className="field mt-1 block">
              <option value="">No document</option>
              {item.candidate_documents.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.title}
                  {d.valid_until ? ` (until ${formatDay(d.valid_until)})` : ""}
                </option>
              ))}
            </select>
          </label>
        )}
        <input name="note" maxLength={2000} placeholder="Note" aria-label="Note" className="field w-64" />
        <button type="submit" className="btn" disabled={pending}>
          Save
        </button>
        {state.error && <p className="note-error w-full">{state.error}</p>}
      </form>
    </details>
  );
}

function SetAside({ jobId, item }: { jobId: string; item: ComplianceItem }) {
  const [state, action, pending] = useActionState(
    recordComplianceStatement.bind(null, jobId, item.rule_id, "not_applicable"),
    initial
  );
  return (
    <details>
      <summary className="text-action">Not applicable</summary>
      <form action={action} className="mt-2 flex flex-wrap gap-2">
        <input name="note" required maxLength={2000} placeholder="Why not?" aria-label="Reason" className="field w-72" />
        <button type="submit" className="btn" disabled={pending}>
          Save
        </button>
        {state.error && <p className="note-error w-full">{state.error}</p>}
      </form>
    </details>
  );
}

function Reopen({ jobId, item }: { jobId: string; item: ComplianceItem }) {
  const [, action, pending] = useActionState(
    recordComplianceStatement.bind(null, jobId, item.rule_id, "reopened"),
    initial
  );
  return (
    <form action={action}>
      <button type="submit" className="text-action" disabled={pending}>
        Reopen
      </button>
    </form>
  );
}

function Row({ jobId, item }: { jobId: string; item: ComplianceItem }) {
  const open = item.state === "open" || item.state === "source_changed";
  const statement = item.statement;
  return (
    <li className="row items-start">
      <div className="min-w-0 max-w-2xl">
        <p className="text-sm text-ink">{item.title}</p>
        <p className="mt-1 text-sm text-muted">{item.requires}</p>
        {item.rule_status === "awaiting_implementation" && (
          <p className="mt-1 text-sm text-warn">Awaiting its implementing act. {item.note}</p>
        )}
        {item.rule_status !== "awaiting_implementation" && item.note && (
          <p className="mt-1 fine">{item.note}</p>
        )}
        <p className="mt-1 fine">
          {item.jurisdiction} ·{" "}
          <a href={item.source_url} className="link" target="_blank" rel="noreferrer">
            {item.source}
          </a>{" "}
          · checked {formatDay(item.last_checked)}
        </p>
        {statement && statement.outcome !== "reopened" && (
          <p className="mt-1 fine">
            {statement.outcome === "verified" ? "Verified" : "Set aside"} {formatDay(statement.created_at)}
            {statement.document && ` with “${statement.document.title}”`}
            {statement.note && `: ${statement.note}`}
          </p>
        )}
        <div className="mt-1 flex gap-4">
          {open ? (
            <>
              <Verify jobId={jobId} item={item} />
              <SetAside jobId={jobId} item={item} />
            </>
          ) : (
            <Reopen jobId={jobId} item={item} />
          )}
        </div>
      </div>
      <span className={open ? "text-sm text-warn" : "text-sm text-muted"}>{STATE_TEXT[item.state]}</span>
    </li>
  );
}

// Compliance checklist (PROJECT_SPEC.md §6, §7; docs/adr/0013): what the
// sources require for this place and kind of work, each verified or set
// aside by the operator. The platform verifies nothing itself and never
// says an operation is allowed.
export default function ComplianceSection({
  jobId,
  propertyId,
  checklist,
}: {
  jobId: string;
  propertyId: string | null;
  checklist: ComplianceChecklist;
}) {
  const country = checklist.location_code?.split("-")[0];
  return (
    <section id="compliance" className="scroll-mt-6">
      <h2 className="section-title">Compliance</h2>
      <p className="mt-1 max-w-2xl text-sm text-muted">
        What the sources require for this place and kind of work. You verify each point; the platform does
        not decide whether an operation may go ahead.
      </p>
      <div className="mt-3">
        <Inputs jobId={jobId} propertyId={propertyId} checklist={checklist} />
      </div>
      {checklist.missing.length > 0 && (
        <ul className="mt-3 space-y-1">
          {checklist.missing.map((m) => (
            <li key={m} className="text-sm text-warn">
              {m}
            </li>
          ))}
        </ul>
      )}
      {checklist.location_code && checklist.work_type && !checklist.country_covered && (
        <p className="mt-3 text-sm text-warn">
          No national rules recorded for {country} yet; only EU rules are listed.
        </p>
      )}
      {checklist.items.length > 0 && (
        <ul className="section-body list">
          {checklist.items.map((item) => (
            <Row key={item.rule_id} jobId={jobId} item={item} />
          ))}
        </ul>
      )}
    </section>
  );
}
