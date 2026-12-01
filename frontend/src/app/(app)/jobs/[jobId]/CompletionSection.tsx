"use client";

import { useActionState } from "react";
import { formatDay } from "@/lib/dates";
import type { CompletionCheck, JobCompletion } from "@/lib/types";
import { type CompletionFormState, completeJob, reopenJob } from "./completionActions";

const initialState: CompletionFormState = { error: null };

function stateClass(check: CompletionCheck): string {
  if (check.state === "open") return "text-sm text-warn";
  if (check.state === "done") return "text-sm text-ink";
  return "text-sm text-muted";
}

// Job completion (PROJECT_SPEC.md §18; docs/adr/0011-job-completion.md):
// what the dossier still lacks, an explicit completion that records the open
// points accepted, and reopening with a reason. Nothing here blocks.
export default function CompletionSection({ jobId, completion }: { jobId: string; completion: JobCompletion }) {
  const [completeState, completeAction, completing] = useActionState(completeJob.bind(null, jobId), initialState);
  const [reopenState, reopenAction, reopening] = useActionState(reopenJob.bind(null, jobId), initialState);

  const open = completion.checks.filter((c) => c.state === "open");
  const current = completion.current;
  const earlier = completion.history.filter((h) => h.reopened_at !== null);

  return (
    <section id="completion" className="scroll-mt-6">
      <h2 className="section-title">
        {current ? `Completed ${formatDay(current.completed_at)}` : "Completion"}
      </h2>

      {current ? (
        <div className="section-body space-y-2">
          {current.note && <p className="text-sm text-ink whitespace-pre-line">{current.note}</p>}
          {current.open_items.length > 0 ? (
            <div>
              <p className="text-sm text-muted">Completed with these points open:</p>
              <ul className="mt-1 space-y-1">
                {current.open_items.map((item) => (
                  <li key={item.code} className="text-sm text-warn">
                    {item.text}
                  </li>
                ))}
              </ul>
            </div>
          ) : (
            <p className="text-sm text-muted">Nothing was open when the job was completed.</p>
          )}
          <details>
            <summary className="text-action">Reopen job</summary>
            <form action={reopenAction} className="mt-2 flex flex-wrap gap-2">
              <input
                name="reason"
                required
                maxLength={1000}
                placeholder="Why? (e.g. second application needed)"
                aria-label="Reason for reopening"
                className="field w-80"
              />
              <button type="submit" className="btn" disabled={reopening}>
                Reopen
              </button>
              {reopenState.error && <p className="note-error w-full">{reopenState.error}</p>}
            </form>
          </details>
        </div>
      ) : (
        <>
          <ul className="section-body list">
            {completion.checks.map((check) => (
              <li key={check.code} className="row">
                <span className="text-sm text-muted">{check.label}</span>
                <span className={stateClass(check)}>{check.text}</span>
              </li>
            ))}
          </ul>
          <form action={completeAction} className="mt-4 max-w-xl space-y-2">
            {open.map((check) => (
              <input key={check.code} type="hidden" name="acknowledged" value={check.code} />
            ))}
            <textarea
              name="note"
              rows={2}
              maxLength={2000}
              placeholder="Note (optional)"
              aria-label="Completion note"
              className="w-full field"
            />
            <div className="flex flex-wrap items-center gap-3">
              <button type="submit" className="btn" disabled={completing}>
                {open.length === 0
                  ? "Complete job"
                  : `Complete with ${open.length} open point${open.length === 1 ? "" : "s"}`}
              </button>
              {open.length > 0 && (
                <span className="fine">The open points are recorded with the completion.</span>
              )}
            </div>
            {completeState.error && <p className="note-error">{completeState.error}</p>}
          </form>
        </>
      )}

      {earlier.length > 0 && (
        <ul className="mt-6 space-y-1">
          {earlier.map((h) => (
            <li key={h.id} className="fine">
              Completed {formatDay(h.completed_at)}, reopened {formatDay(h.reopened_at!)}: {h.reopen_reason}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
