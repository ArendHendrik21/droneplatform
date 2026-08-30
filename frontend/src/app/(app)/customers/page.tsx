import Link from "next/link";
import { backendFetch } from "@/lib/backend";
import type { Customer } from "@/lib/types";
import { createCustomer } from "./actions";

export default async function CustomersPage() {
  const customers = await backendFetch<Customer[]>("/api/v1/customers");

  return (
    <div className="space-y-8">
      <section>
        <h1 className="text-lg font-semibold text-gray-900">Customers</h1>
        <p className="mt-1 text-sm text-gray-500">
          Customers can be attached to a job so its dossier stays complete (PROJECT_SPEC.md §5).
        </p>

        {customers.length === 0 ? (
          <p className="mt-4 text-sm text-gray-500">No customers yet. Create one below.</p>
        ) : (
          <ul className="mt-4 divide-y divide-gray-200 rounded-md border border-gray-200 bg-white">
            {customers.map((customer) => (
              <li key={customer.id}>
                <Link
                  href={`/customers/${customer.id}`}
                  className="flex items-center justify-between px-4 py-3 text-sm hover:bg-gray-50"
                >
                  <span className="font-medium text-gray-900">{customer.name}</span>
                  <span className="text-gray-500">{customer.contact_email ?? customer.contact_phone ?? ""}</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="max-w-sm">
        <h2 className="text-sm font-semibold text-gray-900">New customer</h2>
        <form action={createCustomer} className="mt-2 space-y-2">
          <input
            name="name"
            required
            placeholder="Name"
            className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm"
          />
          <input
            name="contact_email"
            type="email"
            placeholder="Contact email (optional)"
            className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm"
          />
          <input
            name="contact_phone"
            placeholder="Contact phone (optional)"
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
