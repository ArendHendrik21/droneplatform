import { backendFetch } from "@/lib/backend";
import type { Organization } from "@/lib/types";
import TimeZoneForm from "./TimeZoneForm";

export default async function SettingsPage() {
  const organization = await backendFetch<Organization>("/api/v1/organization");
  return (
    <div className="space-y-6">
      <h1 className="text-lg font-semibold text-gray-900">Settings · {organization.name}</h1>
      <section className="max-w-xl">
        <h2 className="text-sm font-semibold text-gray-900">Time zone</h2>
        <p className="mt-1 text-sm text-gray-500">
          Flight logs record time in UTC. Application records state a local date and start hour (EU
          Regulation 2023/564), in this zone. A change applies to new records only; existing records
          keep the zone they were made in.
        </p>
        <div className="mt-3">
          {organization.can_edit_settings ? (
            <TimeZoneForm current={organization.time_zone} />
          ) : (
            <p className="text-sm text-gray-900">
              {organization.time_zone}
              <span className="ml-2 text-xs text-gray-500">
                (only an owner or administrator can change this)
              </span>
            </p>
          )}
        </div>
      </section>
    </div>
  );
}
