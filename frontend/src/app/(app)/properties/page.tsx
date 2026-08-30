import Link from "next/link";
import { backendFetch } from "@/lib/backend";
import type { Property } from "@/lib/types";
import { createProperty } from "./actions";

export default async function PropertiesPage() {
  const properties = await backendFetch<Property[]>("/api/v1/properties");

  return (
    <div className="space-y-8">
      <section>
        <h1 className="text-lg font-semibold text-gray-900">Properties</h1>
        <p className="mt-1 text-sm text-gray-500">
          A property is a field/parcel owned by your organization, not by one customer - the same
          property can be reused across jobs for different customers over time (PROJECT_SPEC.md §5).
        </p>

        {properties.length === 0 ? (
          <p className="mt-4 text-sm text-gray-500">No properties yet. Create one below.</p>
        ) : (
          <ul className="mt-4 divide-y divide-gray-200 rounded-md border border-gray-200 bg-white">
            {properties.map((property) => (
              <li key={property.id}>
                <Link
                  href={`/properties/${property.id}`}
                  className="flex items-center justify-between px-4 py-3 text-sm hover:bg-gray-50"
                >
                  <span className="font-medium text-gray-900">{property.name}</span>
                  <span className="text-gray-500">
                    {property.current_boundary
                      ? `${(property.current_boundary.area_m2 / 10_000).toFixed(2)} ha`
                      : "No boundary yet"}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="max-w-sm">
        <h2 className="text-sm font-semibold text-gray-900">New property</h2>
        <form action={createProperty} className="mt-2 flex gap-2">
          <input
            name="name"
            required
            placeholder="e.g. Field 12"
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
