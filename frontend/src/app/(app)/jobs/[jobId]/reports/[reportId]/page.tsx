import Link from "next/link";
import { notFound } from "next/navigation";
import type { FeatureCollection } from "geojson";
import FlightMap from "@/components/FlightMap";
import { backendFetch, BackendError } from "@/lib/backend";
import {
  NOT_FILLED,
  UNAVAILABLE,
  flightDates,
  formatDateNl,
  formatDurationNl,
  formatHaNl,
  formatLitresNl,
  formatPercentNl,
  recordDisplayRows,
} from "@/lib/reports";
import type { CustomerReportDetail, ReportDelivery, ReportSnapshot } from "@/lib/types";
import DeliveriesSection from "./DeliveriesSection";

// Web preview of a frozen customer report: the same snapshot the PDF was
// rendered from (docs/adr/0007-customer-report.md), so the two cannot differ.
// The content is the grower's report, in Dutch.

function Value({ text, missing = UNAVAILABLE }: { text: string | null | undefined; missing?: string }) {
  if (text === null || text === undefined || text === "") {
    return <span className="italic text-gray-400">{missing}</span>;
  }
  return <>{text}</>;
}

function KeyValues({ rows, missing }: { rows: [string, string | null | undefined][]; missing?: string }) {
  return (
    <dl className="divide-y divide-gray-200 border-y border-gray-200 text-sm">
      {rows.map(([label, value]) => (
        <div key={label} className="grid grid-cols-3 gap-4 py-1.5">
          <dt className="font-medium text-gray-900">{label}</dt>
          <dd className="col-span-2 text-gray-900">
            <Value text={value} missing={missing} />
          </dd>
        </div>
      ))}
    </dl>
  );
}

function Heading({ children }: { children: React.ReactNode }) {
  return <h2 className="mt-8 mb-2 text-base font-semibold text-gray-900">{children}</h2>;
}

function asCollection(map: unknown): FeatureCollection {
  const features = (map as Partial<FeatureCollection> | undefined)?.features ?? [];
  return { type: "FeatureCollection", features };
}

function Coverage({ section }: { section: ReportSnapshot["sections"]["coverage"] }) {
  const map = asCollection(section.map);
  return (
    <>
      <Heading>Dekking</Heading>
      {section.covered_m2 === undefined ? (
        <p className="text-sm text-gray-700">{section.status_text ?? "De dekking is niet berekend."}</p>
      ) : (
        <KeyValues
          rows={[
            ["Perceeloppervlak", formatHaNl(section.parcel_area_m2)],
            [
              "Behandeld binnen perceel",
              `${formatHaNl(section.covered_m2)} (${formatPercentNl(section.coverage_percentage)} van het perceel)`,
            ],
            ["Niet behandeld binnen perceel", formatHaNl(section.uncovered_m2)],
            ["Behandeld buiten perceel", formatHaNl(section.sprayed_outside_m2)],
            ["Meer dan eens behandeld", formatHaNl(section.overlap_m2)],
            ["Toepassingsvluchten", String(section.application_flight_count ?? "")],
          ]}
        />
      )}
      {map.features.length > 0 && (
        <div className="mt-3">
          <FlightMap geojson={map} />
        </div>
      )}
      {section.covered_m2 !== undefined && (
        <p className="mt-2 text-xs text-gray-500">
          {section.method} Rekenstelsel {section.calculation_crs}, methode versie {section.algorithm_version},
          perceelgrens versie {section.boundary_version}.
        </p>
      )}
    </>
  );
}

export default async function ReportPreviewPage({
  params,
}: {
  params: Promise<{ jobId: string; reportId: string }>;
}) {
  const { jobId, reportId } = await params;
  let report: CustomerReportDetail;
  try {
    report = await backendFetch<CustomerReportDetail>(`/api/v1/reports/${reportId}`);
  } catch (error) {
    if (error instanceof BackendError && error.status === 404) notFound();
    throw error;
  }
  if (report.job_id !== jobId) notFound();

  const back = (
    <Link href={`/jobs/${jobId}`} className="text-sm text-gray-500 hover:text-gray-700">
      &larr; Job
    </Link>
  );
  const snapshot = report.snapshot;
  if (report.status !== "ready" || !snapshot) {
    return (
      <div className="space-y-2">
        {back}
        <p className="text-sm text-gray-700">
          Version {report.version} is {report.status === "failed" ? "failed" : "still being generated"}.
        </p>
      </div>
    );
  }

  const deliveries = await backendFetch<ReportDelivery[]>(`/api/v1/reports/${reportId}/deliveries`);
  const { job, sections } = snapshot;
  const flights = sections.flights;
  const field = sections.field;
  const application = sections.application;
  const quality = sections.data_quality;

  return (
    <div className="max-w-3xl">
      <div className="flex items-center justify-between">
        {back}
        <a
          href={`/api/reports/${report.id}/pdf`}
          className="rounded-md bg-gray-900 px-4 py-2 text-sm font-medium text-white"
        >
          Download PDF
        </a>
      </div>
      <p className="mt-2 text-xs text-gray-400">
        Preview of version {report.version} - exactly what the PDF shows. SHA-256 of the PDF:{" "}
        <span className="font-mono">{report.pdf_sha256}</span>
      </p>

      <DeliveriesSection jobId={jobId} reportId={report.id} deliveries={deliveries} />

      <h2 className="mt-8 text-sm font-semibold text-gray-900">The report</h2>
      <article className="mt-2 rounded-md border border-gray-200 bg-white p-8">
        <h1 className="text-2xl font-bold text-gray-900">Behandelrapport</h1>
        <p className="mb-4 text-gray-500">Opdracht {job.reference}</p>
        <KeyValues
          rows={[
            ["Opdrachtgever", job.customer_name],
            ["Perceel", job.property_name],
            ["Dienst", job.service_requested],
            ["Geplande datum", formatDateNl(job.planned_date)],
            ["Uitgevoerd op", flightDates(snapshot)],
            ["Uitvoerder", snapshot.organization.name],
            ["Rapport", `versie ${snapshot.version}, opgesteld ${snapshot.generated_at_local}`],
          ]}
        />

        {sections.coverage.included && <Coverage section={sections.coverage} />}

        {field.included && (
          <>
            <Heading>Perceel</Heading>
            <KeyValues
              rows={[
                ["Naam", field.property_name],
                ["Perceelreferentie", field.parcel_reference],
                ["Oppervlakte volgens perceelgrens", formatHaNl(field.boundary?.area_m2)],
                [
                  "Herkomst perceelgrens",
                  field.boundary
                    ? `${field.boundary.source_label}${
                        field.boundary.source_reference ? ` (${field.boundary.source_reference})` : ""
                      }, versie ${field.boundary.version}`
                    : null,
                ],
              ]}
            />
            {!sections.coverage.included && field.boundary?.feature != null && (
              <div className="mt-3">
                <FlightMap geojson={asCollection({ features: [field.boundary.feature] })} />
              </div>
            )}
          </>
        )}

        {flights.included && flights.items && flights.totals && (
          <>
            <Heading>Vluchten</Heading>
            {flights.items.length === 0 ? (
              <p className="text-sm text-gray-700">Er zijn geen vluchten aan deze opdracht gekoppeld.</p>
            ) : (
              <table className="w-full text-left text-sm">
                <thead className="bg-gray-50 text-xs text-gray-700">
                  <tr>
                    {["Datum", "Tijd", "Soort", "Toestel", "Duur", "Oppervlak", "Volume"].map((h) => (
                      <th key={h} className="px-2 py-1.5 font-semibold">
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-200">
                  {flights.items.map((item) => (
                    <tr key={item.flight_id}>
                      <td className="px-2 py-1.5">
                        <Value text={formatDateNl(item.local_date)} />
                      </td>
                      <td className="px-2 py-1.5">
                        <Value
                          text={
                            item.local_start
                              ? `${item.local_start}${item.local_end ? `-${item.local_end}` : ""}${
                                  item.time_source === "file_name_unverified" ? " *" : ""
                                }`
                              : null
                          }
                        />
                      </td>
                      <td className="px-2 py-1.5">{item.flight_type_label}</td>
                      <td className="px-2 py-1.5">
                        <Value text={item.aircraft} />
                      </td>
                      <td className="px-2 py-1.5">
                        <Value text={formatDurationNl(item.duration_seconds)} />
                      </td>
                      <td className="px-2 py-1.5">
                        <Value text={formatHaNl(item.covered_area_m2)} />
                      </td>
                      <td className="px-2 py-1.5">
                        <Value text={formatLitresNl(item.application_volume_liters)} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            {flights.items.some((i) => i.time_source === "file_name_unverified") && (
              <p className="mt-2 text-xs text-gray-500">
                * Tijd uit de bestandsnaam van de drone; de tijdzone daarvan is niet bevestigd.
              </p>
            )}
          </>
        )}

        {application.included && (
          <>
            <Heading>Registratie gewasbescherming</Heading>
            {!application.records || application.records.length === 0 ? (
              <p className="text-sm text-gray-700">Voor deze opdracht is geen registratie vastgelegd.</p>
            ) : (
              <>
                <p className="mb-2 text-xs text-gray-500">{application.note}</p>
                {application.records.map((record, index) => (
                  <div key={record.record_id} className="mb-4">
                    {application.records!.length > 1 && (
                      <h3 className="mb-1 text-sm font-semibold text-gray-900">Registratie {index + 1}</h3>
                    )}
                    <table className="w-full text-left text-sm">
                      <thead className="bg-gray-50 text-xs text-gray-700">
                        <tr>
                          <th className="px-2 py-1.5 font-semibold">Gegeven</th>
                          <th className="px-2 py-1.5 font-semibold">Waarde</th>
                          <th className="px-2 py-1.5 font-semibold">Herkomst</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-gray-200">
                        {recordDisplayRows(record).map((row) => (
                          <tr key={row.label}>
                            <td className="px-2 py-1.5 font-medium">{row.label}</td>
                            <td className="px-2 py-1.5">
                              <Value text={row.value} missing={NOT_FILLED} />
                            </td>
                            <td className="px-2 py-1.5 text-gray-600">{row.origin}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ))}
              </>
            )}
          </>
        )}

        {snapshot.operator_note && (
          <>
            <Heading>Opmerking van de uitvoerder</Heading>
            <p className="text-sm whitespace-pre-line text-gray-900">{snapshot.operator_note}</p>
            <p className="mt-1 text-xs text-gray-500">Deze tekst is door de uitvoerder zelf geschreven.</p>
          </>
        )}

        {(quality.included || snapshot.excluded_sections.length > 0) && (
          <Heading>Datakwaliteit en beperkingen</Heading>
        )}
        {quality.included &&
          (quality.items && quality.items.length > 0 ? (
            <ul className="list-disc space-y-1 pl-5 text-sm text-gray-900">
              {quality.items.map((item, index) => (
                <li key={`${item.code}-${index}`}>{item.text}</li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-gray-700">Geen meldingen bij de gegevens van deze opdracht.</p>
          ))}
        {snapshot.excluded_sections.length > 0 && (
          <p className="mt-2 text-sm text-gray-900">
            Op verzoek van de uitvoerder niet in dit rapport opgenomen:{" "}
            {snapshot.excluded_sections.map((e) => e.title).join(", ")}.
          </p>
        )}

        <p className="mt-8 text-xs text-gray-500">{snapshot.disclaimer}</p>
      </article>
    </div>
  );
}
