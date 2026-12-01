import Link from "next/link";
import { notFound } from "next/navigation";
import { backendFetch, BackendError } from "@/lib/backend";
import { CUSTOMER_KINDS } from "@/lib/documents";
import { REPORT_LANGUAGES, type Customer, type StoredDocument } from "@/lib/types";
import DocumentsSection from "../../documents/DocumentsSection";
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
  const documents = await backendFetch<StoredDocument[]>(`/api/v1/documents?customer_id=${customerId}`);
  const today = new Date().toISOString().slice(0, 10);

  return (
    <div className="page">
      <div>
        <Link href="/customers" className="text-sm text-muted hover:text-ink">
          &larr; Customers
        </Link>
        <h1 className="page-title mt-1">{customer.name}</h1>
      </div>

      <section className="max-w-md">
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
          <p className="sub-title pt-4">Billing address (for quotes and invoices)</p>
          {(
            [
              ["billing_address_line", "Address", customer.billing_address_line],
              ["billing_postal_code", "Postal code", customer.billing_postal_code],
              ["billing_city", "City", customer.billing_city],
              ["billing_country_code", "Country (2 letters)", customer.billing_country_code],
              ["vat_number", "VAT number (business customers)", customer.vat_number],
            ] as const
          ).map(([name, label, value]) => (
            <label key={name} className="block text-xs text-muted">
              {label}
              <input name={name} defaultValue={value ?? ""} className="mt-1 w-full field" />
            </label>
          ))}
          <label className="block text-xs text-muted">
            Report language
            <select name="report_language" defaultValue={customer.report_language ?? ""} className="mt-1 w-full field">
              <option value="">Nederlands (default)</option>
              {REPORT_LANGUAGES.filter((l) => l.value !== "nl").map((l) => (
                <option key={l.value} value={l.value}>
                  {l.label}
                </option>
              ))}
            </select>
          </label>
          <button type="submit" className="btn">
            Save
          </button>
        </form>
      </section>

      <DocumentsSection
        title="Documents"
        documents={documents}
        target={{ customerId, path: `/customers/${customerId}` }}
        kinds={CUSTOMER_KINDS}
        today={today}
      />
    </div>
  );
}
