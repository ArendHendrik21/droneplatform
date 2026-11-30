import Link from "next/link";
import { notFound } from "next/navigation";
import type { FeatureCollection } from "geojson";
import { backendFetch, BackendError } from "@/lib/backend";
import type { Observation, Property, PropertyBoundary } from "@/lib/types";
import { categoryLabel } from "@/lib/observations";
import { formatDay } from "@/lib/dates";
import { drawBoundary, importBoundaryGeoJson, updateProperty } from "./actions";
import PropertyBoundaryMap from "./PropertyBoundaryMap";
import BrpImportForm from "./BrpImportForm";

function describeSource(source: PropertyBoundary["source_type"]): string {
  switch (source) {
    case "drawn":
      return "Drawn on map";
    case "imported":
      return "Imported (GeoJSON)";
    case "derived_from_flight":
      return "Derived from a flight";
  }
}

export default async function PropertyDetailPage({
  params,
}: {
  params: Promise<{ propertyId: string }>;
}) {
  const { propertyId } = await params;

  let property: Property;
  try {
    property = await backendFetch<Property>(`/api/v1/properties/${propertyId}`);
  } catch (error) {
    if (error instanceof BackendError && error.status === 404) {
      notFound();
    }
    throw error;
  }

  const [boundaryGeoJson, history, observations] = await Promise.all([
    backendFetch<FeatureCollection>(`/api/v1/properties/${propertyId}/boundary/geojson`),
    backendFetch<PropertyBoundary[]>(`/api/v1/properties/${propertyId}/boundary/history`),
    backendFetch<Observation[]>(`/api/v1/properties/${propertyId}/observations`),
  ]);

  const boundUpdate = updateProperty.bind(null, propertyId);
  const boundDraw = drawBoundary.bind(null, propertyId);
  const boundImport = importBoundaryGeoJson.bind(null, propertyId);

  return (
    <div className="space-y-8">
      <div>
        <Link href="/properties" className="text-sm text-muted hover:text-ink">
          &larr; Properties
        </Link>
        <h1 className="page-title mt-1">{property.name}</h1>
        {property.current_boundary && (
          <p className="text-sm text-muted">
            Current boundary: version {property.current_boundary.version},{" "}
            {(property.current_boundary.area_m2 / 10_000).toFixed(2)} ha (
            {describeSource(property.current_boundary.source_type)})
          </p>
        )}
      </div>

      <section>
        <h2 className="section-title">Boundary</h2>
        <p className="mt-1 text-xs text-faint">
          Draw or edit the boundary on the map, then Save. Editing never overwrites history - the
          previous boundary remains available below.
        </p>
        <div className="mt-2">
          <PropertyBoundaryMap existingBoundary={boundaryGeoJson} onSave={boundDraw} />
        </div>
      </section>

      <section className="max-w-lg">
        <h2 className="section-title">Take the boundary from the BRP (Netherlands)</h2>
        <p className="mt-1 text-xs text-faint">
          Paste a point inside the parcel as latitude, longitude (in Google Maps: right-click the field and
          click the coordinates). The registered crop parcel there (BRP Gewaspercelen, RVO via PDOK) becomes
          the next boundary version.
        </p>
        <BrpImportForm propertyId={propertyId} />
      </section>

      <section className="max-w-lg">
        <h2 className="section-title">Import boundary from GeoJSON</h2>
        <p className="mt-1 text-xs text-faint">
          Paste a GeoJSON Polygon or MultiPolygon geometry (not a full FeatureCollection).
        </p>
        <form action={boundImport} className="mt-2 space-y-2">
          <textarea
            name="geojson"
            rows={4}
            placeholder={'{"type":"Polygon","coordinates":[[[...]]]}'}
            className="w-full rounded-md border border-rule px-3 py-2 font-mono text-xs"
          />
          <button
            type="submit"
            className="rounded-md border border-rule px-4 py-2 text-sm font-medium text-ink"
          >
            Import
          </button>
        </form>
      </section>

      <section>
        <h2 className="section-title">Observations</h2>
        {observations.length === 0 ? (
          <p className="meta section-body">
            Nothing recorded on this parcel yet. Observations are recorded from a job.
          </p>
        ) : (
          <ul className="section-body list">
            {observations.map((o) => (
              <li key={o.id} className="grid grid-cols-[9rem_1fr] gap-6 py-3 text-sm">
                <span className="numbers text-muted">{formatDay(o.observed_at.slice(0, 10))}</span>
                <span>
                  <span className="font-medium text-ink">{categoryLabel(o.category)}</span>
                  {o.status === "proposed" && <span className="note-warn"> · proposal, not reviewed</span>}
                  <span className="block whitespace-pre-line text-ink">{o.description}</span>
                  {o.job_id && (
                    <Link href={`/jobs/${o.job_id}`} className="fine link">
                      Job
                    </Link>
                  )}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>

      {history.length > 0 && (
        <section>
          <h2 className="section-title">Boundary history</h2>
          <ul className="mt-2 list">
            {history.map((version) => (
              <li key={version.id} className="row text-sm">
                <div>
                  <p className="font-medium text-ink">
                    Version {version.version} - {describeSource(version.source_type)}
                  </p>
                  <p className="text-xs text-muted">
                    {new Date(version.created_at).toLocaleString()}
                  </p>
                  {version.source_reference && (
                    <p className="text-xs text-muted">{version.source_reference}</p>
                  )}
                </div>
                <div className="text-right">
                  <p className="text-ink">{(version.area_m2 / 10_000).toFixed(2)} ha</p>
                  <p className="text-xs text-muted">
                    {version.superseded_at ? "Superseded" : "Current"}
                  </p>
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section className="max-w-md">
        <h2 className="section-title">Details</h2>
        <form action={boundUpdate} className="mt-2 space-y-2">
          <label className="block text-xs text-muted">
            Name
            <input
              name="name"
              defaultValue={property.name}
              required
              className="mt-0.5 w-full field"
            />
          </label>
          <label className="block text-xs text-muted">
            Parcel reference
            <input
              name="parcel_reference"
              defaultValue={property.parcel_reference ?? ""}
              placeholder="Official parcel (IACS) identifier"
              className="mt-0.5 w-full field"
            />
            <span className="mt-0.5 block text-[11px] text-faint">
              New application records for jobs on this property start with this value.
            </span>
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
