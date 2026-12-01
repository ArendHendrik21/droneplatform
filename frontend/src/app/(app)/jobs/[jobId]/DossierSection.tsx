import { formatBytes } from "@/lib/documents";
import type { JobFile, JobFileKind } from "@/lib/types";

export const KIND_HEADING: Record<JobFileKind, string> = {
  flight_source: "Flight source files",
  document: "Documents",
  observation_photo: "Observation photos",
  report: "Customer reports",
  quote: "Quotes",
  invoice: "Invoices",
};

const ORDER: JobFileKind[] = ["flight_source", "document", "observation_photo", "report", "quote", "invoice"];

export function fileDetails(file: JobFile): string {
  return [
    file.label !== file.filename ? file.filename : null,
    file.note,
    file.size_bytes !== null ? formatBytes(file.size_bytes) : null,
    file.state !== "current" ? file.state : null,
  ]
    .filter(Boolean)
    .join(" · ");
}

// Every stored file of the job in one place, and the whole dossier as one
// download (PROJECT_SPEC.md §16, §22; docs/adr/0018-job-dossier.md).
export default function DossierSection({ jobId, files }: { jobId: string; files: JobFile[] }) {
  const groups = ORDER.map((kind) => ({ kind, files: files.filter((f) => f.kind === kind) })).filter(
    (g) => g.files.length > 0,
  );
  return (
    <section id="dossier" className="scroll-mt-6">
      <h2 className="section-title">All files</h2>
      <p className="mt-1 max-w-xl text-sm text-muted">
        Everything stored for this job, as uploaded or generated. The complete dossier also holds all data as JSON, the
        treatment records and a manifest with the checksum of every file.{" "}
        <a href={`/api/jobs/${jobId}/dossier`} className="link">
          Download complete dossier (.zip)
        </a>
      </p>
      {groups.length === 0 ? (
        <p className="section-body text-sm text-muted">No files yet.</p>
      ) : (
        groups.map((group) => (
          <div key={group.kind} className="section-body">
            <h3 className="text-sm font-semibold text-ink">
              {KIND_HEADING[group.kind]} <span className="font-normal text-muted">{group.files.length}</span>
            </h3>
            <ul className="list mt-1">
              {group.files.map((file) => (
                <li key={file.id} className="row">
                  <div className="min-w-0">
                    <a href={file.href} className={file.state === "current" ? "link" : "link text-muted"}>
                      {file.label}
                    </a>
                    {fileDetails(file) && <p className="fine">{fileDetails(file)}</p>}
                  </div>
                </li>
              ))}
            </ul>
          </div>
        ))
      )}
    </section>
  );
}
