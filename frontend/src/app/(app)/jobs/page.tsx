import Link from "next/link";
import { backendFetch } from "@/lib/backend";
import type { Customer, Job, Property } from "@/lib/types";
import { createJob } from "./actions";

export default async function JobsPage() {
  const [jobs, customers, properties] = await Promise.all([
    backendFetch<Job[]>("/api/v1/jobs"),
    backendFetch<Customer[]>("/api/v1/customers"),
    backendFetch<Property[]>("/api/v1/properties"),
  ]);

  return (
    <div className="space-y-8">
      <section>
        <h1 className="text-lg font-semibold text-gray-900">Jobs</h1>
        <p className="mt-1 text-sm text-gray-500">
          A job is the central record a flight upload attaches to (PROJECT_SPEC.md §3).
        </p>

        {jobs.length === 0 ? (
          <p className="mt-4 text-sm text-gray-500">No jobs yet. Create one below.</p>
        ) : (
          <ul className="mt-4 divide-y divide-gray-200 rounded-md border border-gray-200 bg-white">
            {jobs.map((job) => (
              <li key={job.id}>
                <Link
                  href={`/jobs/${job.id}`}
                  className="flex items-center justify-between px-4 py-3 text-sm hover:bg-gray-50"
                >
                  <span>
                    <span className="font-medium text-gray-900">{job.reference}</span>
                    {job.customer_name && (
                      <span className="ml-2 text-gray-500">&middot; {job.customer_name}</span>
                    )}
                  </span>
                  <span className="text-gray-500">{job.status}</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="max-w-md">
        <h2 className="text-sm font-semibold text-gray-900">New job</h2>
        <form action={createJob} className="mt-2 space-y-2">
          <input
            name="reference"
            required
            placeholder="e.g. Van Dijk - Field 12"
            className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm"
          />

          <div className="flex gap-2">
            <select
              name="customer_id"
              className="flex-1 rounded-md border border-gray-300 px-3 py-2 text-sm"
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
              className="flex-1 rounded-md border border-gray-300 px-3 py-2 text-sm"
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
          <p className="text-xs text-gray-400">
            Need a new customer or property?{" "}
            <Link href="/customers" className="text-blue-700 hover:text-blue-900">
              Add a customer
            </Link>{" "}
            or{" "}
            <Link href="/properties" className="text-blue-700 hover:text-blue-900">
              add a property
            </Link>{" "}
            first, then create the job.
          </p>

          <div className="flex gap-2">
            <input
              name="service_requested"
              placeholder="Service requested (optional)"
              className="flex-1 rounded-md border border-gray-300 px-3 py-2 text-sm"
            />
            <input
              type="date"
              name="planned_date"
              className="rounded-md border border-gray-300 px-3 py-2 text-sm"
            />
          </div>
          <textarea
            name="notes"
            rows={2}
            placeholder="Notes (optional)"
            className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm"
          />

          <button
            type="submit"
            className="rounded-md bg-gray-900 px-4 py-2 text-sm font-medium text-white"
          >
            Create
          </button>
        </form>
      </section>
    </div>
  );
}
