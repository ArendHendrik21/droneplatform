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
  knownOf,
  recordDisplayRows,
  showReportAircraft,
} from "@/lib/reports";
import type { CustomerReportDetail, ReportDelivery, ReportSnapshot } from "@/lib/types";
import DeliveriesSection from "./DeliveriesSection";

// Web preview of a frozen customer report: the same snapshot the PDF was
// rendered from (docs/adr/0007-customer-report.md), so the two cannot differ.
// The content is the grower's report, in Dutch.

function Value({ text, missing = UNAVAILABLE }: { text: string | null | undefined; missing?: string }) {
  if (text === null || text === undefined || text === "") {
    return <span className="italic text-faint">{missing}</span>;
  }
  return <>{text}</>;
}

function KeyValues({ rows, missing }: { rows: [string, string | null | undefined][]; missing?: string }) {
  return (
    <dl className="divide-y divide-rule border-y border-rule text-sm">
      {rows.map(([label, value]) => (
        <div key={label} className="grid grid-cols-3 gap-4 py-1.5">
          <dt className="font-medium text-ink">{label}</dt>
          <dd className="col-span-2 text-ink">
            <Value text={value} missing={missing} />
          </dd>
        </div>
      ))}
    </dl>
  );
}

function Heading({ children }: { children: React.ReactNode }) {
  return <h2 className="mt-8 mb-2 text-base font-semibold text-ink">{children}</h2>;
}

function asCollection(map: unknown): FeatureCollection {
  const features = (map as Partial<FeatureCollection> | undefined)?.features ?? [];
  return { type: "FeatureCollection", features };
}

function Coverage({
  section,
  marks,
}: {
  section: ReportSnapshot["sections"]["coverage"];
  marks: unknown[];
}) {
  const base = asCollection(section.map);
  const map: FeatureCollection = { type: "FeatureCollection", features: [...base.features, ...(marks as FeatureCollection["features"])] };
  return (
    <>
      <Heading>Dekking</Heading>
      {section.covered_m2 === undefined ? (
        <p className="text-sm text-ink">{section.status_text ?? "De dekking is niet berekend."}</p>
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
        <p className="mt-2 text-xs text-muted">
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
    <Link href={`/jobs/${jobId}`} className="text-sm text-muted hover:text-ink">
      &larr; Job
    </Link>
  );
  const snapshot = report.snapshot;
  if (report.status !== "ready" || !snapshot) {
    return (
      <div className="space-y-2">
        {back}
        <p className="text-sm text-ink">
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
  const observationsSection = sections.observations;
  const marks =
    observationsSection?.included && observationsSection.items
      ? observationsSection.items.map((i) => i.feature)
      : [];

  return (
    <div className="max-w-3xl">
      <div className="flex items-center justify-between">
        {back}
        <a
          href={`/api/reports/${report.id}/pdf`}
          className="btn"
        >
          Download PDF
        </a>
      </div>
      <p className="mt-2 text-xs text-faint">
        Preview of version {report.version} - exactly what the PDF shows. SHA-256 of the PDF:{" "}
        <span className="font-mono">{report.pdf_sha256}</span>
      </p>

      <DeliveriesSection jobId={jobId} reportId={report.id} deliveries={deliveries} />

      <h2 className="mt-8 text-sm font-semibold text-ink">The report</h2>
      <article className="mt-2 rounded-md border border-rule bg-white p-8">
        <h1 className="text-2xl font-bold text-ink">Behandelrapport</h1>
        <p className="mb-4 text-muted">Opdracht {job.reference}</p>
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

        {sections.coverage.included && <Coverage section={sections.coverage} marks={marks} />}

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

        {observationsSection?.included && (
          <>
            <Heading>Waarnemingen</Heading>
            {!observationsSection.items || observationsSection.items.length === 0 ? (
              <p className="text-sm text-ink">Bij deze opdracht zijn geen waarnemingen vastgelegd.</p>
            ) : (
              <>
                <p className="mb-2 text-xs text-muted">{observationsSection.note}</p>
                <table className="w-full text-left text-sm">
                  <thead className="border-b border-rule text-xs text-muted">
                    <tr>
                      {["Nr.", "Gezien op", "Soort", "Ernst", "Omschrijving"].map((h) => (
                        <th key={h} className="px-2 py-1.5 font-normal">
                          {h}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-rule">
                    {observationsSection.items.map((item) => (
                      <tr key={item.number}>
                        <td className="px-2 py-1.5 align-top">{item.number}</td>
                        <td className="px-2 py-1.5 align-top">
                          {formatDateNl(item.local_date)} {item.local_time}
                        </td>
                        <td className="px-2 py-1.5 align-top">{item.category_label}</td>
                        <td className="px-2 py-1.5 align-top">{item.severity_label}</td>
                        <td className="px-2 py-1.5 align-top whitespace-pre-line">
                          {item.description}
                          {item.photos && item.photos.length > 0 && (
                            <span className="block text-xs text-muted">
                              {item.photos.length === 1 ? "1 foto" : `${item.photos.length} foto's`} in de pdf
                            </span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </>
            )}
          </>
        )}

        {flights.included && flights.items && flights.totals && (
          <>
            <Heading>Vluchten</Heading>
            {flights.items.length === 0 ? (
              <p className="text-sm text-ink">Er zijn geen vluchten aan deze opdracht gekoppeld.</p>
            ) : (
              <table className="w-full text-left text-sm">
                <thead className="border-b border-rule text-xs text-muted">
                  <tr>
                    {["Datum", "Tijd", "Soort", "Toestel", "Duur", "Oppervlak", "Volume"].map((h) => (
                      <th key={h} className="px-2 py-1.5 font-semibold">
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-rule">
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
              <p className="mt-2 text-xs text-muted">
                * Tijd uit de bestandsnaam van de drone; de tijdzone daarvan is niet bevestigd.
              </p>
            )}
            {showReportAircraft(flights) && flights.aircraft && (
              <>
                <p className="mt-4 text-sm text-ink">Uitgevoerd met {flights.aircraft.length} toestellen</p>
                <table className="mt-1 w-full text-left text-sm">
                  <thead className="border-b border-rule text-xs text-muted">
                    <tr>
                      {["Toestel", "Type", "Serienummer", "Vluchten", "Duur", "Volume"].map((h) => (
                        <th key={h} className="px-2 py-1.5 font-semibold">
                          {h}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-rule">
                    {flights.aircraft.map((row) => (
                      <tr key={row.identifier}>
                        <td className="px-2 py-1.5">
                          <Value text={row.label} missing="geen naam in bestand" />
                        </td>
                        <td className="px-2 py-1.5">
                          <Value text={row.make_model} />
                        </td>
                        <td className="px-2 py-1.5">{row.identifier}</td>
                        <td className="px-2 py-1.5">{row.flight_count}</td>
                        <td className="px-2 py-1.5">
                          <Value
                            text={knownOf(
                              formatDurationNl(row.duration_seconds),
                              row.duration_known_count,
                              row.flight_count
                            )}
                          />
                        </td>
                        <td className="px-2 py-1.5">
                          {row.application_flight_count > 0 ? (
                            <Value
                              text={knownOf(
                                formatLitresNl(row.application_volume_liters),
                                row.volume_known_count,
                                row.application_flight_count
                              )}
                            />
                          ) : (
                            <Value text={null} missing="geen toepassingsvlucht" />
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {(flights.unidentified_aircraft_flight_count ?? 0) > 0 && (
                  <p className="mt-2 text-xs text-muted">
                    {flights.unidentified_aircraft_flight_count} vlucht
                    {flights.unidentified_aircraft_flight_count === 1 ? "" : "en"} zonder serienummer in het
                    bronbestand; niet aan een toestel toegewezen.
                  </p>
                )}
              </>
            )}
          </>
        )}

        {application.included && (
          <>
            <Heading>Registratie gewasbescherming</Heading>
            {!application.records || application.records.length === 0 ? (
              <p className="text-sm text-ink">Voor deze opdracht is geen registratie vastgelegd.</p>
            ) : (
              <>
                <p className="mb-2 text-xs text-muted">{application.note}</p>
                {application.records.map((record, index) => (
                  <div key={record.record_id} className="mb-4">
                    {application.records!.length > 1 && (
                      <h3 className="mb-1 text-sm font-semibold text-ink">Registratie {index + 1}</h3>
                    )}
                    <table className="w-full text-left text-sm">
                      <thead className="border-b border-rule text-xs text-muted">
                        <tr>
                          <th className="px-2 py-1.5 font-semibold">Gegeven</th>
                          <th className="px-2 py-1.5 font-semibold">Waarde</th>
                          <th className="px-2 py-1.5 font-semibold">Herkomst</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-rule">
                        {recordDisplayRows(record).map((row) => (
                          <tr key={row.label}>
                            <td className="px-2 py-1.5 font-medium">{row.label}</td>
                            <td className="px-2 py-1.5">
                              <Value text={row.value} missing={NOT_FILLED} />
                            </td>
                            <td className="px-2 py-1.5 text-muted">{row.origin}</td>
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
            <p className="text-sm whitespace-pre-line text-ink">{snapshot.operator_note}</p>
            <p className="mt-1 text-xs text-muted">Deze tekst is door de uitvoerder zelf geschreven.</p>
          </>
        )}

        {(quality.included || snapshot.excluded_sections.length > 0) && (
          <Heading>Datakwaliteit en beperkingen</Heading>
        )}
        {quality.included &&
          (quality.items && quality.items.length > 0 ? (
            <ul className="list-disc space-y-1 pl-5 text-sm text-ink">
              {quality.items.map((item, index) => (
                <li key={`${item.code}-${index}`}>{item.text}</li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-ink">Geen meldingen bij de gegevens van deze opdracht.</p>
          ))}
        {snapshot.excluded_sections.length > 0 && (
          <p className="mt-2 text-sm text-ink">
            Op verzoek van de uitvoerder niet in dit rapport opgenomen:{" "}
            {snapshot.excluded_sections.map((e) => e.title).join(", ")}.
          </p>
        )}

        <p className="mt-8 text-xs text-muted">{snapshot.disclaimer}</p>
      </article>
    </div>
  );
}
