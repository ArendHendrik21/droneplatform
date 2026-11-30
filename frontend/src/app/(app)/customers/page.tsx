import Link from "next/link";
import { backendFetch } from "@/lib/backend";
import type { Customer } from "@/lib/types";
import { createCustomer } from "./actions";

export default async function CustomersPage() {
  const customers = await backendFetch<Customer[]>("/api/v1/customers");

  return (
    <div className="page">
      <section>
        <h1 className="page-title">Customers</h1>

        {customers.length === 0 ? (
          <p className="mt-4 text-sm text-muted">No customers yet. Create one below.</p>
        ) : (
          <ul className="mt-4 list">
            {customers.map((customer) => (
              <li key={customer.id}>
                <Link
                  href={`/customers/${customer.id}`}
                  className="flex items-center justify-between py-3 text-sm hover:underline hover:underline-offset-4"
                >
                  <span className="font-medium text-ink">{customer.name}</span>
                  <span className="text-muted">{customer.contact_email ?? customer.contact_phone ?? ""}</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="max-w-sm">
        <h2 className="section-title">New customer</h2>
        <form action={createCustomer} className="mt-2 space-y-2">
          <input
            name="name"
            required
            placeholder="Name"
            className="w-full field"
          />
          <input
            name="contact_email"
            type="email"
            placeholder="Contact email (optional)"
            className="w-full field"
          />
          <input
            name="contact_phone"
            placeholder="Contact phone (optional)"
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
