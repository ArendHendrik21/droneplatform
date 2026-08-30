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
        <Link href="/customers" className="text-sm text-gray-500 hover:text-gray-700">
          &larr; Customers
        </Link>
        <h1 className="mt-1 text-lg font-semibold text-gray-900">{customer.name}</h1>
      </div>

      <section className="max-w-sm">
        <h2 className="text-sm font-semibold text-gray-900">Details</h2>
        <form action={boundUpdate} className="mt-2 space-y-2">
          <label className="block text-xs text-gray-500">
            Name
            <input
              name="name"
              defaultValue={customer.name}
              required
              className="mt-1 w-full rounded-md border border-gray-300 px-3 py-2 text-sm"
            />
          </label>
          <label className="block text-xs text-gray-500">
            Contact email
            <input
              name="contact_email"
              type="email"
              defaultValue={customer.contact_email ?? ""}
              className="mt-1 w-full rounded-md border border-gray-300 px-3 py-2 text-sm"
            />
          </label>
          <label className="block text-xs text-gray-500">
            Contact phone
            <input
              name="contact_phone"
              defaultValue={customer.contact_phone ?? ""}
              className="mt-1 w-full rounded-md border border-gray-300 px-3 py-2 text-sm"
            />
          </label>
          <button
            type="submit"
            className="rounded-md bg-gray-900 px-4 py-2 text-sm font-medium text-white"
          >
            Save
          </button>
        </form>
      </section>
    </div>
  );
}
