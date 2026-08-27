import Link from "next/link";
import { backendFetch } from "@/lib/backend";
import type { Job } from "@/lib/types";
import { createJob } from "./actions";

export default async function JobsPage() {
  const jobs = await backendFetch<Job[]>("/api/v1/jobs");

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
                  <span className="font-medium text-gray-900">{job.reference}</span>
                  <span className="text-gray-500">{job.status}</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="max-w-sm">
        <h2 className="text-sm font-semibold text-gray-900">New job</h2>
        <form action={createJob} className="mt-2 flex gap-2">
          <input
            name="reference"
            required
            placeholder="e.g. Van Dijk - Field 12"
            className="flex-1 rounded-md border border-gray-300 px-3 py-2 text-sm"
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
