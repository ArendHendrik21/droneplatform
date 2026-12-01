"use client";

import Link from "next/link";
import { useActionState, useState, useTransition } from "react";
import {
  AREA_BASIS_LABEL,
  BILLING_FIELD_LABEL,
  STATUS_LABEL,
  formatAreaHa,
  formatEuro,
} from "@/lib/commercial";
import type { CommercialDocument, CommercialSummary } from "@/lib/types";
import LinesEditor from "./LinesEditor";
import {
  type DocumentFormState,
  cancelInvoice,
  createInvoice,
  createQuote,
  creditInvoice,
  decideQuote,
  markInvoicePaid,
  saveInvoice,
  saveQuote,
  skipQuote,
  unskipQuote,
} from "./commercialActions";

const initialState: DocumentFormState = { error: null, saved: false };

// Quote, invoice, and the comparison between what was agreed, executed and
// invoiced (PROJECT_SPEC.md §8, §17, §18; docs/adr/0010-quotes-invoices.md).
export default function CommercialSection({ jobId, summary }: { jobId: string; summary: CommercialSummary }) {
  const [pending, startTransition] = useTransition();
  const [error, setError] = useState<string | null>(null);

  function run(action: () => Promise<string | null>) {
    setError(null);
    startTransition(async () => {
      const result = await action();
      if (result) setError(result);
    });
  }

  const activeQuotes = summary.quotes.filter((q) => q.status !== "cancelled");
  const draftQuote = summary.quotes.find((q) => q.status === "draft");
  const draftInvoice = summary.invoices.find((i) => i.status === "draft");
  const hasQuoteToInvoice = summary.quotes.some((q) => q.status === "accepted" || q.status === "sent");

  return (
    <section id="commercial" className="scroll-mt-6">
      <h2 className="section-title">Quote and invoice</h2>

      <dl className="numbers section-body grid grid-cols-3 gap-x-8 sm:max-w-xl">
        {(
          [
            ["Quoted", summary.quoted],
            ["Executed", summary.executed],
            ["Invoiced", summary.invoiced],
          ] as const
        ).map(([label, leg]) => (
          <div key={label}>
            <dt className="text-xs text-muted">{label}</dt>
            <dd className="text-lg font-semibold text-ink">{formatAreaHa(leg.area_m2)}</dd>
          </div>
        ))}
      </dl>
      <p className="fine mt-1">
        Executed = area covered inside the parcel, calculated from the flights. Differences over 2% are flagged.
      </p>
      {summary.warnings.length > 0 && (
        <ul className="mt-2 space-y-1">
          {summary.warnings.map((w) => (
            <li key={w.code} className="note-warn">
              {w.text}
            </li>
          ))}
        </ul>
      )}
      {summary.missing_billing_details.length > 0 && (
        <p className="note-warn mt-2">
          Before sending a quote or invoice, fill in your{" "}
          {summary.missing_billing_details.map((f) => BILLING_FIELD_LABEL[f] ?? f).join(", ")} in{" "}
          <Link href="/settings" className="link">
            Settings
          </Link>
          .
        </p>
      )}
      {error && <p className="note-error mt-2">{error}</p>}

      <h3 className="sub-title mt-8">Quote</h3>
      {summary.quote_skipped ? (
        <p className="meta mt-2">
          No quote for this job: {summary.quote_skip_reason}{" "}
          <button type="button" className="text-action" disabled={pending} onClick={() => run(() => unskipQuote(jobId))}>
            Undo
          </button>
        </p>
      ) : (
        <>
          {activeQuotes.length > 0 && (
            <ul className="section-body list">
              {activeQuotes.map((quote) => (
                <DocumentRow key={quote.id} document={quote}>
                  {quote.status === "sent" && (
                    <>
                      <button type="button" className="text-action" disabled={pending}
                        onClick={() => run(() => decideQuote(jobId, quote.id, "accepted"))}>
                        Accepted
                      </button>
                      <button type="button" className="text-sm text-muted hover:text-ink" disabled={pending}
                        onClick={() => run(() => decideQuote(jobId, quote.id, "declined"))}>
                        Declined
                      </button>
                    </>
                  )}
                </DocumentRow>
              ))}
            </ul>
          )}
          {draftQuote ? (
            <DraftEditor
              key={draftQuote.id}
              document={draftQuote}
              action={saveQuote.bind(null, jobId, draftQuote.id)}
              extra={
                <div className="flex flex-wrap gap-2">
                  <label className="text-sm text-muted">
                    Valid until{" "}
                    <input type="date" name="valid_until" defaultValue={draftQuote.valid_until ?? ""} className="field" />
                  </label>
                  <input name="terms" defaultValue={draftQuote.terms ?? ""} placeholder="Terms (optional)"
                    className="field flex-1" />
                </div>
              }
              secondary={
                <>
                  <button type="submit" name="then" value="send" className="text-action">
                    Save and mark as sent
                  </button>
                  <button type="button" className="text-sm text-muted hover:text-ink" disabled={pending}
                    onClick={() => run(() => decideQuote(jobId, draftQuote.id, "cancelled"))}>
                    Discard draft
                  </button>
                </>
              }
            />
          ) : (
            <div className="mt-3 flex flex-wrap items-baseline gap-4">
              <button type="button" className="text-action" disabled={pending} onClick={() => run(() => createQuote(jobId))}>
                New quote
              </button>
              {activeQuotes.length === 0 && <SkipQuote jobId={jobId} />}
            </div>
          )}
        </>
      )}

      <h3 className="sub-title mt-8">Invoice</h3>
      {summary.invoices.filter((i) => i.status !== "cancelled" && i.status !== "draft").length > 0 && (
        <ul className="section-body list">
          {summary.invoices
            .filter((i) => i.status !== "cancelled" && i.status !== "draft")
            .map((invoice) => (
              <DocumentRow key={invoice.id} document={invoice}>
                {invoice.status === "issued" && (
                  <button type="button" className="text-action" disabled={pending}
                    onClick={() => run(() => markInvoicePaid(jobId, invoice.id))}>
                    {invoice.credits_invoice_id ? "Mark settled" : "Mark paid"}
                  </button>
                )}
                {!invoice.credits_invoice_id && !draftInvoice && invoice.total_cents - invoice.credited_cents > 0 && (
                  <button type="button" className="text-action" disabled={pending}
                    onClick={() => run(() => creditInvoice(jobId, invoice.id))}>
                    Credit
                  </button>
                )}
              </DocumentRow>
            ))}
        </ul>
      )}
      {draftInvoice ? (
        <DraftEditor
          key={draftInvoice.id}
          document={draftInvoice}
          action={saveInvoice.bind(null, jobId, draftInvoice.id)}
          secondary={
            <>
              <button type="submit" name="then" value="issue" className="text-action">
                Save and issue
              </button>
              <button type="button" className="text-sm text-muted hover:text-ink" disabled={pending}
                onClick={() => run(() => cancelInvoice(jobId, draftInvoice.id))}>
                Discard draft
              </button>
            </>
          }
        />
      ) : (
        <div className="mt-3 flex flex-wrap items-baseline gap-4 text-sm">
          <span className="text-muted">New invoice:</span>
          {hasQuoteToInvoice && (
            <button type="button" className="text-action" disabled={pending}
              onClick={() => run(() => createInvoice(jobId, "quoted"))}>
              from the quote
            </button>
          )}
          {summary.executed.area_m2 !== null && (
            <button type="button" className="text-action" disabled={pending}
              onClick={() => run(() => createInvoice(jobId, "executed"))}>
              with the executed area
            </button>
          )}
          <button type="button" className="text-action" disabled={pending}
            onClick={() => run(() => createInvoice(jobId, "manual"))}>
            empty
          </button>
        </div>
      )}
    </section>
  );
}

function DocumentRow({ document, children }: { document: CommercialDocument; children?: React.ReactNode }) {
  const kind = document.kind === "quote" ? "quotes" : "invoices";
  return (
    <li className="row text-sm">
      <span>
        <span className="font-medium text-ink">{document.number}</span>
        <span className="text-muted">
          {document.credits_invoice_number && ` · credit for ${document.credits_invoice_number}`}
          {" "}
          · {STATUS_LABEL[document.status] ?? document.status} · {formatEuro(document.total_cents)} incl. VAT
          {document.area_m2 !== null && ` · ${formatAreaHa(document.area_m2)}`}
          {document.area_basis && ` (${AREA_BASIS_LABEL[document.area_basis] ?? document.area_basis})`}
          {document.credited_cents > 0 &&
            (document.credited_cents >= document.total_cents
              ? " · fully credited"
              : ` · ${formatEuro(document.credited_cents)} credited`)}
        </span>
      </span>
      <span className="flex items-baseline gap-4">
        {children}
        {document.pdf_ready ? (
          <a href={`/api/${kind}/${document.id}/pdf`} className="text-action">
            PDF
          </a>
        ) : (
          <span className="fine">PDF being prepared</span>
        )}
      </span>
    </li>
  );
}

function DraftEditor({
  document,
  action,
  extra,
  secondary,
}: {
  document: CommercialDocument;
  action: (prev: DocumentFormState, formData: FormData) => Promise<DocumentFormState>;
  extra?: React.ReactNode;
  secondary: React.ReactNode;
}) {
  const [state, formAction, pending] = useActionState(action, initialState);
  return (
    <form action={formAction} className="mt-3 space-y-3">
      <p className="fine">
        {document.credits_invoice_number
          ? `Draft credit for invoice ${document.credits_invoice_number}. Remove or lower lines for a partial credit; the amounts are subtracted. Once issued it gets a number and cannot be changed.`
          : <>
              Draft {document.kind}
              {document.area_basis && ` · ${AREA_BASIS_LABEL[document.area_basis] ?? document.area_basis}`}. Once{" "}
              {document.kind === "quote" ? "sent" : "issued"} it gets a number and cannot be changed.
            </>}
      </p>
      <LinesEditor initial={document.lines} />
      {extra}
      <input name="notes" defaultValue={document.notes ?? ""} placeholder="Note on the document (optional)"
        className="field w-full" />
      <div className="flex flex-wrap items-baseline gap-4">
        <button type="submit" className="btn" disabled={pending}>
          {pending ? "Saving…" : "Save draft"}
        </button>
        {secondary}
      </div>
      {state.error && <p className="note-error">{state.error}</p>}
      {state.saved && !state.error && <p className="fine">Saved.</p>}
    </form>
  );
}

function SkipQuote({ jobId }: { jobId: string }) {
  const [state, formAction, pending] = useActionState(skipQuote.bind(null, jobId), initialState);
  return (
    <details>
      <summary className="text-sm text-muted hover:text-ink">No quote for this job</summary>
      <form action={formAction} className="mt-2 flex flex-wrap gap-2">
        <input name="reason" required maxLength={1000} placeholder="Why not? (e.g. fixed seasonal price)"
          className="field w-80" />
        <button type="submit" className="btn" disabled={pending}>
          Record
        </button>
        {state.error && <p className="note-error w-full">{state.error}</p>}
      </form>
    </details>
  );
}
