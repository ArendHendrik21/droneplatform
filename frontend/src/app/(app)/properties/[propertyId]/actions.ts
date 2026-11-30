"use server";

import { revalidatePath } from "next/cache";
import type { Geometry } from "geojson";
import { backendFetch, BackendError } from "@/lib/backend";

export async function updateProperty(propertyId: string, formData: FormData) {
  const name = String(formData.get("name") ?? "").trim();
  if (!name) {
    throw new Error("Name is required");
  }
  const body: { name: string; parcel_reference?: string | null } = { name };
  if (formData.has("parcel_reference")) {
    // Blank clears it; the backend stores null.
    body.parcel_reference = String(formData.get("parcel_reference") ?? "").trim() || null;
  }
  await backendFetch(`/api/v1/properties/${propertyId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  revalidatePath(`/properties/${propertyId}`);
  revalidatePath("/properties");
}

async function saveBoundary(
  propertyId: string,
  endpoint: "draw" | "import",
  geometry: Geometry
): Promise<{ error?: string }> {
  try {
    await backendFetch(`/api/v1/properties/${propertyId}/boundary/${endpoint}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ geometry }),
    });
  } catch (error) {
    if (error instanceof BackendError) {
      const detail = (error.body as { detail?: string } | null)?.detail;
      return { error: detail ?? "Failed to save boundary" };
    }
    throw error;
  }
  revalidatePath(`/properties/${propertyId}`);
  return {};
}

export async function drawBoundary(propertyId: string, geometry: Geometry) {
  return saveBoundary(propertyId, "draw", geometry);
}

export async function importBoundaryGeoJson(propertyId: string, formData: FormData) {
  const raw = String(formData.get("geojson") ?? "").trim();
  if (!raw) {
    throw new Error("Paste a GeoJSON Polygon or MultiPolygon geometry");
  }
  let geometry: Geometry;
  try {
    geometry = JSON.parse(raw) as Geometry;
  } catch {
    throw new Error("That is not valid JSON");
  }
  const result = await saveBoundary(propertyId, "import", geometry);
  if (result.error) {
    throw new Error(result.error);
  }
}
