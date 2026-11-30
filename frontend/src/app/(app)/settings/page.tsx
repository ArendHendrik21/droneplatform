import { backendFetch } from "@/lib/backend";
import type { Organization } from "@/lib/types";
import TimeZoneForm from "./TimeZoneForm";
import BillingForm from "./BillingForm";

export default async function SettingsPage() {
  const organization = await backendFetch<Organization>("/api/v1/organization");
  return (
    <div className="page">
      <h1 className="page-title">Settings · {organization.name}</h1>
      <section className="max-w-xl">
        <h2 className="section-title">Time zone</h2>
        <p className="mt-1 text-sm text-muted">
          Flight logs record time in UTC. Application records state a local date and start hour (EU
          Regulation 2023/564), in this zone. A change applies to new records only; existing records
          keep the zone they were made in.
        </p>
        <div className="mt-3">
          {organization.can_edit_settings ? (
            <TimeZoneForm current={organization.time_zone} />
          ) : (
            <p className="text-sm text-ink">
              {organization.time_zone}
              <span className="ml-2 text-xs text-muted">
                (only an owner or administrator can change this)
              </span>
            </p>
          )}
        </div>
      </section>

      <section className="max-w-xl">
        <h2 className="section-title">Billing details</h2>
        <p className="mt-1 text-sm text-muted">
          Printed as the sender on quotes and invoices. A quote or invoice keeps the details it was sent
          with; changes apply to the next one.
        </p>
        {organization.can_edit_settings ? (
          <BillingForm organization={organization} />
        ) : (
          <p className="meta mt-3">Only an owner or administrator can change these.</p>
        )}
      </section>
    </div>
  );
}
