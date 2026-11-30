import Link from "next/link";
import { backendFetch } from "@/lib/backend";
import type { Customer, Job, Property } from "@/lib/types";
import { createJob } from "./actions";
import { formatDay } from "@/lib/dates";

export default async function JobsPage() {
  const [jobs, customers, properties] = await Promise.all([
    backendFetch<Job[]>("/api/v1/jobs"),
    backendFetch<Customer[]>("/api/v1/customers"),
    backendFetch<Property[]>("/api/v1/properties"),
  ]);

  return (
    <div className="page">
      <section>
        <h1 className="page-title">Jobs</h1>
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
          <input
            name="reference"
            required
            placeholder="e.g. Van Dijk - Field 12"
            className="w-full field"
          />

          <div className="flex gap-2">
            <select
              name="customer_id"
              className="flex-1 field"
              defaultValue=""
            >
              <option value="">No customer selected</option>
              {customers.map((customer) => (
                <option key={customer.id} value={customer.id}>
                  {customer.name}
                </option>
              ))}
            </select>
            <select
              name="property_id"
              className="flex-1 field"
              defaultValue=""
            >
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
            <input
              name="service_requested"
              placeholder="Service requested (optional)"
              className="flex-1 field"
            />
            <input
              type="date"
              name="planned_date"
              className="field"
            />
          </div>
          <textarea
            name="notes"
            rows={2}
            placeholder="Notes (optional)"
            className="w-full field"
          />

          <button
            type="submit"
            className="btn"
          >
            Create
          </button>
        </form>
      </section>
    </div>
  );
}
