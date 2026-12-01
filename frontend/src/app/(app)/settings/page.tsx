import { backendFetch } from "@/lib/backend";
import { ORGANIZATION_KINDS } from "@/lib/documents";
import type { CalendarFeedStatus, Organization, OrganizationExport, StoredDocument } from "@/lib/types";
import DocumentsSection from "../documents/DocumentsSection";
import CalendarSection from "./CalendarSection";
import ExportSection from "./ExportSection";
import TimeZoneForm from "./TimeZoneForm";
import BillingForm from "./BillingForm";
import UasRegistrationForm from "./UasRegistrationForm";

export default async function SettingsPage() {
  const [organization, documents, calendarFeed] = await Promise.all([
    backendFetch<Organization>("/api/v1/organization"),
    backendFetch<StoredDocument[]>("/api/v1/documents?scope=organization"),
    backendFetch<CalendarFeedStatus>("/api/v1/calendar-feed"),
  ]);
  // Exporting is for owners and administrators, as editing settings is.
  const exports = organization.can_edit_settings
    ? await backendFetch<OrganizationExport[]>("/api/v1/organization/exports")
    : null;
  const today = new Date().toISOString().slice(0, 10);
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

      <section className="max-w-xl">
        <h2 className="section-title">UAS operator registration</h2>
        <p className="mt-1 text-sm text-muted">
          The country where the organization is registered as a UAS operator (residence, or principal place of
          business for a company; Regulation (EU) 2019/947 art. 14). Work in another country adds the
          cross-border steps to the compliance checklist.
        </p>
        <div className="mt-3">
          {organization.can_edit_settings ? (
            <UasRegistrationForm current={organization.uas_registration_country ?? null} />
          ) : (
            <p className="text-sm text-ink">{organization.uas_registration_country ?? "Not set"}</p>
          )}
        </div>
      </section>

      <DocumentsSection
        title="Permits, certificates and insurance"
        intro="Operator registration, authorizations, pilot and user certificates, insurance and subsidy decisions. A job shows any that are not valid on its planned date or flight days."
        documents={documents}
        target={{ path: "/settings" }}
        kinds={ORGANIZATION_KINDS}
        today={today}
      />

      <CalendarSection status={calendarFeed} />

      {exports && <ExportSection exports={exports} />}
    </div>
  );
}
