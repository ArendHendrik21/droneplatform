"use client";

import { useActionState, useEffect, useRef } from "react";
import { formatDay } from "@/lib/dates";
import { DOCUMENT_KIND_LABEL, formatBytes, validity } from "@/lib/documents";
import type { DocumentKind, StoredDocument } from "@/lib/types";
import {
  type DocumentFormState,
  type DocumentTarget,
  uploadDocument,
  uploadDocumentVersion,
  withdrawDocument,
} from "./actions";

const initial: DocumentFormState = { error: null };

function ValidityText({ document, today }: { document: StoredDocument; today: string }) {
  const state = validity(document, today);
  if (state === "expired") {
    return <span className="text-sm text-warn">Expired {formatDay(document.valid_until!)}</span>;
  }
  if (state === "not_yet") {
    return <span className="text-sm text-warn">Valid from {formatDay(document.valid_from!)}</span>;
  }
  if (document.valid_until) {
    return (
      <span className={state === "expiring" ? "text-sm text-warn" : "text-sm text-muted"}>
        Valid until {formatDay(document.valid_until)}
      </span>
    );
  }
  return null;
}

function NewVersion({ document, path }: { document: StoredDocument; path: string }) {
  const [state, action, pending] = useActionState(uploadDocumentVersion.bind(null, document.id, path), initial);
  const details = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    if (state.done && details.current) details.current.open = false;
  }, [state.done]);
  return (
    <details ref={details}>
      <summary className="text-action">New version</summary>
      <form action={action} className="mt-2 flex flex-wrap items-end gap-2">
        <input type="file" name="file" required aria-label="File" className="text-sm" />
        <label className="text-xs text-muted">
          Valid until
          <input type="date" name="valid_until" className="field mt-1 block" />
        </label>
        <button type="submit" className="btn" disabled={pending}>
          Upload
        </button>
        {state.error && <p className="note-error w-full">{state.error}</p>}
      </form>
    </details>
  );
}

function Withdraw({ document, path }: { document: StoredDocument; path: string }) {
  const [state, action, pending] = useActionState(withdrawDocument.bind(null, document.id, path), initial);
  return (
    <details>
      <summary className="text-action">Withdraw</summary>
      <form action={action} className="mt-2 flex flex-wrap gap-2">
        <input name="reason" required maxLength={1000} placeholder="Why?" aria-label="Reason" className="field w-72" />
        <button type="submit" className="btn" disabled={pending}>
          Withdraw
        </button>
        {state.error && <p className="note-error w-full">{state.error}</p>}
      </form>
    </details>
  );
}

function AddDocument({ target, kinds }: { target: DocumentTarget; kinds: DocumentKind[] }) {
  const [state, action, pending] = useActionState(uploadDocument.bind(null, target), initial);
  const form = useRef<HTMLFormElement>(null);
  useEffect(() => {
    if (state.done) form.current?.reset();
  }, [state.done]);
  return (
    <details className="mt-4">
      <summary className="text-action">Add document</summary>
      <form ref={form} action={action} className="mt-3 grid max-w-xl grid-cols-2 gap-x-3 gap-y-2">
        <label className="col-span-2 text-xs text-muted">
          File (PDF, image, Word or Excel, up to 25 MB)
          <input type="file" name="file" required className="mt-1 block text-sm text-ink" />
        </label>
        <label className="text-xs text-muted">
          Type
          <select name="kind" required defaultValue={kinds[0]} className="field mt-1 block w-full">
            {kinds.map((kind) => (
              <option key={kind} value={kind}>
                {DOCUMENT_KIND_LABEL[kind]}
              </option>
            ))}
          </select>
        </label>
        <label className="text-xs text-muted">
          Title
          <input name="title" required maxLength={200} className="field mt-1 block w-full" />
        </label>
        <label className="text-xs text-muted">
          Issued by
          <input name="issued_by" maxLength={200} className="field mt-1 block w-full" />
        </label>
        <label className="text-xs text-muted">
          Reference or number
          <input name="reference" maxLength={120} className="field mt-1 block w-full" />
        </label>
        <label className="text-xs text-muted">
          Valid from
          <input type="date" name="valid_from" className="field mt-1 block w-full" />
        </label>
        <label className="text-xs text-muted">
          Valid until
          <input type="date" name="valid_until" className="field mt-1 block w-full" />
        </label>
        <div className="col-span-2 flex items-center gap-3">
          <button type="submit" className="btn" disabled={pending}>
            Upload
          </button>
          {state.error && <p className="note-error">{state.error}</p>}
        </div>
      </form>
    </details>
  );
}

// Documents for the organization, a customer or a job
// (docs/adr/0012-documents.md). The file is kept as uploaded; a renewal is a
// new version, and nothing is deleted.
export default function DocumentsSection({
  title,
  intro,
  documents,
  target,
  kinds,
  today,
  calendarLink = false,
}: {
  title: string;
  intro?: string;
  calendarLink?: boolean;
  documents: StoredDocument[];
  target: DocumentTarget;
  kinds: DocumentKind[];
  today: string;
}) {
  return (
    <section id="documents" className="scroll-mt-6">
      <h2 className="section-title">{title}</h2>
      {intro && <p className="mt-1 max-w-xl text-sm text-muted">{intro}</p>}
      {calendarLink && (
        <p className="mt-1 max-w-xl text-sm text-muted">
          <a href="/api/documents/calendar" className="link">
            Download the end dates for your calendar
          </a>{" "}
          (.ics, with reminders 30 and 7 days before). Import it again after adding or renewing a document.
        </p>
      )}
      {documents.length === 0 ? (
        <p className="section-body text-sm text-muted">No documents yet.</p>
      ) : (
        <ul className="section-body list">
          {documents.map((document) => (
            <li key={document.id} className="row items-start">
              <div className="min-w-0">
                <a href={`/api/documents/${document.id}/file`} className="link">
                  {document.title}
                </a>
                <p className="fine">
                  {[
                    DOCUMENT_KIND_LABEL[document.kind],
                    document.issued_by,
                    document.reference,
                    `${document.original_filename}, ${formatBytes(document.size_bytes)}`,
                    document.supersedes_id ? "new version" : null,
                    target.jobId === undefined && document.job_id ? "on a job" : null,
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </p>
                <div className="mt-1 flex gap-4">
                  <NewVersion document={document} path={target.path} />
                  <Withdraw document={document} path={target.path} />
                </div>
              </div>
              <ValidityText document={document} today={today} />
            </li>
          ))}
        </ul>
      )}
      <AddDocument target={target} kinds={kinds} />
    </section>
  );
}
