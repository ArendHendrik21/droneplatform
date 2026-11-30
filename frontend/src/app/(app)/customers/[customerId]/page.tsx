import Link from "next/link";
import { notFound } from "next/navigation";
import { backendFetch, BackendError } from "@/lib/backend";
import type { Customer } from "@/lib/types";
import { updateCustomer } from "./actions";

export default async function CustomerDetailPage({
  params,
}: {
  params: Promise<{ customerId: string }>;
}) {
  const { customerId } = await params;

  let customer: Customer;
  try {
    customer = await backendFetch<Customer>(`/api/v1/customers/${customerId}`);
  } catch (error) {
    if (error instanceof BackendError && error.status === 404) {
      notFound();
    }
    throw error;
  }

  const boundUpdate = updateCustomer.bind(null, customerId);

  return (
    <div className="space-y-8">
      <div>
        <Link href="/customers" className="text-sm text-muted hover:text-ink">
          &larr; Customers
        </Link>
        <h1 className="page-title mt-1">{customer.name}</h1>
      </div>

      <section className="max-w-sm">
        <h2 className="section-title">Details</h2>
        <form action={boundUpdate} className="mt-2 space-y-2">
          <label className="block text-xs text-muted">
            Name
            <input
              name="name"
              defaultValue={customer.name}
              required
              className="mt-1 w-full field"
            />
          </label>
          <label className="block text-xs text-muted">
            Contact email
            <input
              name="contact_email"
              type="email"
              defaultValue={customer.contact_email ?? ""}
              className="mt-1 w-full field"
            />
          </label>
          <label className="block text-xs text-muted">
            Contact phone
            <input
              name="contact_phone"
              defaultValue={customer.contact_phone ?? ""}
              className="mt-1 w-full field"
            />
          </label>
          <button
            type="submit"
            className="btn"
          >
            Save
          </button>
        </form>
      </section>
    </div>
  );
}
