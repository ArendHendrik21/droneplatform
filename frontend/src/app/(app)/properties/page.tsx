import Link from "next/link";
import { backendFetch } from "@/lib/backend";
import type { Property } from "@/lib/types";
import { createProperty } from "./actions";

export default async function PropertiesPage() {
  const properties = await backendFetch<Property[]>("/api/v1/properties");

  return (
    <div className="page">
      <section>
        <h1 className="page-title">Properties</h1>

        {properties.length === 0 ? (
          <p className="mt-4 text-sm text-muted">No properties yet. Create one below.</p>
        ) : (
          <ul className="mt-4 list">
            {properties.map((property) => (
              <li key={property.id}>
                <Link
                  href={`/properties/${property.id}`}
                  className="flex items-center justify-between py-3 text-sm hover:underline hover:underline-offset-4"
                >
                  <span className="font-medium text-ink">{property.name}</span>
                  <span className="text-muted">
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
        <h2 className="section-title">New property</h2>
        <form action={createProperty} className="mt-2 flex gap-2">
          <input
            name="name"
            required
            placeholder="e.g. Field 12"
            className="flex-1 field"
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
