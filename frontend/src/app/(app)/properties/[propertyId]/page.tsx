import Link from "next/link";
import { notFound } from "next/navigation";
import type { FeatureCollection } from "geojson";
import { backendFetch, BackendError } from "@/lib/backend";
import type { Property, PropertyBoundary } from "@/lib/types";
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

  const [boundaryGeoJson, history] = await Promise.all([
    backendFetch<FeatureCollection>(`/api/v1/properties/${propertyId}/boundary/geojson`),
    backendFetch<PropertyBoundary[]>(`/api/v1/properties/${propertyId}/boundary/history`),
  ]);

  const boundUpdate = updateProperty.bind(null, propertyId);
  const boundDraw = drawBoundary.bind(null, propertyId);
  const boundImport = importBoundaryGeoJson.bind(null, propertyId);

  return (
    <div className="space-y-8">
      <div>
        <Link href="/properties" className="text-sm text-gray-500 hover:text-gray-700">
          &larr; Properties
        </Link>
        <h1 className="mt-1 text-lg font-semibold text-gray-900">{property.name}</h1>
        {property.current_boundary && (
          <p className="text-sm text-gray-500">
            Current boundary: version {property.current_boundary.version},{" "}
            {(property.current_boundary.area_m2 / 10_000).toFixed(2)} ha (
            {describeSource(property.current_boundary.source_type)})
          </p>
        )}
      </div>

      <section>
        <h2 className="text-sm font-semibold text-gray-900">Boundary</h2>
        <p className="mt-1 text-xs text-gray-400">
          Draw or edit the boundary on the map, then Save. Editing never overwrites history - the
          previous boundary remains available below.
        </p>
        <div className="mt-2">
          <PropertyBoundaryMap existingBoundary={boundaryGeoJson} onSave={boundDraw} />
        </div>
      </section>

      <section className="max-w-lg">
        <h2 className="text-sm font-semibold text-gray-900">Take the boundary from the BRP (Netherlands)</h2>
        <p className="mt-1 text-xs text-gray-400">
          Paste a point inside the parcel as latitude, longitude (in Google Maps: right-click the field and
          click the coordinates). The registered crop parcel there (BRP Gewaspercelen, RVO via PDOK) becomes
          the next boundary version.
        </p>
        <BrpImportForm propertyId={propertyId} />
      </section>

      <section className="max-w-lg">
        <h2 className="text-sm font-semibold text-gray-900">Import boundary from GeoJSON</h2>
        <p className="mt-1 text-xs text-gray-400">
          Paste a GeoJSON Polygon or MultiPolygon geometry (not a full FeatureCollection).
        </p>
        <form action={boundImport} className="mt-2 space-y-2">
          <textarea
            name="geojson"
            rows={4}
            placeholder={'{"type":"Polygon","coordinates":[[[...]]]}'}
            className="w-full rounded-md border border-gray-300 px-3 py-2 font-mono text-xs"
          />
          <button
            type="submit"
            className="rounded-md border border-gray-300 px-4 py-2 text-sm font-medium text-gray-700"
          >
            Import
          </button>
        </form>
      </section>

      {history.length > 0 && (
        <section>
          <h2 className="text-sm font-semibold text-gray-900">Boundary history</h2>
          <ul className="mt-2 divide-y divide-gray-200 rounded-md border border-gray-200 bg-white">
            {history.map((version) => (
              <li key={version.id} className="flex items-center justify-between px-4 py-3 text-sm">
                <div>
                  <p className="font-medium text-gray-900">
                    Version {version.version} - {describeSource(version.source_type)}
                  </p>
                  <p className="text-xs text-gray-500">
                    {new Date(version.created_at).toLocaleString()}
                  </p>
                  {version.source_reference && (
                    <p className="text-xs text-gray-500">{version.source_reference}</p>
                  )}
                </div>
                <div className="text-right">
                  <p className="text-gray-900">{(version.area_m2 / 10_000).toFixed(2)} ha</p>
                  <p className="text-xs text-gray-500">
                    {version.superseded_at ? "Superseded" : "Current"}
                  </p>
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section className="max-w-md">
        <h2 className="text-sm font-semibold text-gray-900">Details</h2>
        <form action={boundUpdate} className="mt-2 space-y-2">
          <label className="block text-xs text-gray-600">
            Name
            <input
              name="name"
              defaultValue={property.name}
              required
              className="mt-0.5 w-full rounded-md border border-gray-300 px-3 py-2 text-sm"
            />
          </label>
          <label className="block text-xs text-gray-600">
            Parcel reference
            <input
              name="parcel_reference"
              defaultValue={property.parcel_reference ?? ""}
              placeholder="Official parcel (IACS) identifier"
              className="mt-0.5 w-full rounded-md border border-gray-300 px-3 py-2 text-sm"
            />
            <span className="mt-0.5 block text-[11px] text-gray-400">
              New application records for jobs on this property start with this value.
            </span>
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
