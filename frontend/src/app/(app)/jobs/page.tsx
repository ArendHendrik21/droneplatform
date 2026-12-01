import Link from "next/link";
import { backendFetch } from "@/lib/backend";
import type { AttentionResponse, Customer, Job, Property } from "@/lib/types";
import { DOCUMENT_KIND_LABEL } from "@/lib/documents";
import { formatEuro } from "@/lib/commercial";
import { createJob } from "./actions";
import { formatDay } from "@/lib/dates";

export default async function JobsPage() {
  const [jobs, customers, properties, attention] = await Promise.all([
    backendFetch<Job[]>("/api/v1/jobs"),
    backendFetch<Customer[]>("/api/v1/customers"),
    backendFetch<Property[]>("/api/v1/properties"),
    backendFetch<AttentionResponse>("/api/v1/attention"),
  ]);
  const openByJob = new Map(attention.jobs.map((j) => [j.job_id, j]));
  const organizationItems = attention.documents.length + attention.overdue_invoices.length;

  return (
    <div className="page">
      <section>
        <h1 className="page-title">Jobs</h1>
        {organizationItems > 0 && (
          <div className="mt-6">
            <h2 className="section-title">Needs attention</h2>
            <ul className="section-body list">
              {attention.documents.map((d) => (
                <li key={d.id} className="row">
                  <Link href="/settings#documents" className="link text-sm">
                    {DOCUMENT_KIND_LABEL[d.kind]} &ldquo;{d.title}&rdquo;
                  </Link>
                  <span className="text-sm text-warn">
                    {d.expired ? "Expired" : "Expires"} {formatDay(d.valid_until)}
                  </span>
                </li>
              ))}
              {attention.overdue_invoices.map((i) => (
                <li key={i.id} className="row">
                  <Link href={`/jobs/${i.job_id}#commercial`} className="link text-sm">
                    Invoice {i.number} · {i.job_reference}
                  </Link>
                  <span className="text-sm text-warn">
                    {formatEuro(i.total_cents)}, {i.days_overdue} day
                    {i.days_overdue === 1 ? "" : "s"} overdue
                  </span>
                </li>
              ))}
            </ul>
          </div>
        )}

        {organizationItems > 0 && jobs.length > 0 && <h2 className="section-title mt-10">All jobs</h2>}
        {jobs.length === 0 ? (
          <p className="meta section-body">No jobs yet. Create one below.</p>
        ) : (
          <ul className="list mt-4">
            {jobs.map((job) => (
              <li key={job.id}>
                <Link href={`/jobs/${job.id}`} className="group grid grid-cols-[7rem_1fr] gap-6 py-3 text-sm">
                  <span className="numbers text-muted">
                    {job.planned_date ? formatDay(job.planned_date) : "No date"}
                  </span>
                  <span>
                    <span className="font-medium text-ink group-hover:underline group-hover:underline-offset-4">
                      {job.reference}
                    </span>
                    {job.status === "completed" && <span className="ml-2 text-xs text-muted">completed</span>}
                    {job.status !== "completed" && (openByJob.get(job.id)?.open_count ?? 0) > 0 && (
                      <span className="ml-2 text-xs text-warn" title={openByJob.get(job.id)!.open_labels.join(", ")}>
                        {openByJob.get(job.id)!.open_count} open
                      </span>
                    )}
                    {(job.customer_name || job.property_name) && (
                      <span className="block text-muted">
                        {[job.customer_name, job.property_name].filter(Boolean).join(" · ")}
                      </span>
                    )}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="max-w-xl">
        <h2 className="section-title">New job</h2>
        <form action={createJob} className="section-body space-y-2">
          <input name="reference" required placeholder="e.g. Van Dijk - Field 12" className="w-full field" />

          <div className="flex gap-2">
            <select name="customer_id" className="flex-1 field" defaultValue="">
              <option value="">No customer selected</option>
              {customers.map((customer) => (
                <option key={customer.id} value={customer.id}>
                  {customer.name}
                </option>
              ))}
            </select>
            <select name="property_id" className="flex-1 field" defaultValue="">
              <option value="">No property selected</option>
              {properties.map((property) => (
                <option key={property.id} value={property.id}>
                  {property.name}
                </option>
              ))}
            </select>
          </div>
          <p className="text-xs text-faint">
            Need a new customer or property?{" "}
            <Link href="/customers" className="link">
              Add a customer
            </Link>{" "}
            or{" "}
            <Link href="/properties" className="link">
              add a property
            </Link>{" "}
            first, then create the job.
          </p>

          <div className="flex gap-2">
            <input name="service_requested" placeholder="Service requested (optional)" className="flex-1 field" />
            <input type="date" name="planned_date" className="field" />
          </div>
          <textarea name="notes" rows={2} placeholder="Notes (optional)" className="w-full field" />

          <button type="submit" className="btn">
            Create
          </button>
        </form>
      </section>
    </div>
  );
}
