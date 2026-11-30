// "lat, lon" as copied from a map app (Google Maps: right-click → the
// coordinates, latitude first). Also accepts a space or a semicolon as the
// separator, and decimal commas when the separator is a semicolon.
export function parseLatLon(input: string): { latitude: number; longitude: number } | null {
  const text = input.trim();
  if (!text) return null;
  let parts: string[];
  if (text.includes(";")) {
    parts = text.split(";").map((p) => p.trim().replace(",", "."));
  } else if (text.includes(",")) {
    parts = text.split(",").map((p) => p.trim());
  } else {
    parts = text.split(/\s+/);
  }
  if (parts.length !== 2) return null;
  const [latitude, longitude] = parts.map(Number);
  if (!Number.isFinite(latitude) || !Number.isFinite(longitude)) return null;
  if (Math.abs(latitude) > 90 || Math.abs(longitude) > 180) return null;
  return { latitude, longitude };
}
