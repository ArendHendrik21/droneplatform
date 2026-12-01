import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { ObservationPhoto } from "@/lib/types";

vi.mock("./photoActions", () => ({
  uploadObservationPhoto: vi.fn(async () => ({ error: null })),
  withdrawObservationPhoto: vi.fn(async () => ({ error: null })),
}));

import ObservationPhotos, { formatDistance, formatTaken } from "./ObservationPhotos";

function photo(overrides: Partial<ObservationPhoto>): ObservationPhoto {
  return {
    id: "p1",
    observation_id: "o1",
    original_filename: "IMG_0001.JPG",
    mime_type: "image/jpeg",
    size_bytes: 1000,
    sha256_checksum: "a".repeat(64),
    width_px: 64,
    height_px: 48,
    taken_at: "2026-06-01T10:15:00",
    exif_latitude: 52.5481,
    exif_longitude: 5.7351,
    distance_to_observation_m: 13.2,
    far_from_spot: false,
    caption: "Meeldauw",
    uploaded_by_user_id: null,
    created_at: "2026-06-01T09:00:00Z",
    withdrawn_at: null,
    withdrawn_reason: null,
    ...overrides,
  };
}

describe("ObservationPhotos", () => {
  it("shows each photo with its EXIF time and distance from the spot", () => {
    render(
      <ObservationPhotos
        jobId="j1"
        observationId="o1"
        photos={[
          photo({}),
          photo({ id: "p2", caption: null, distance_to_observation_m: 1430, far_from_spot: true }),
          photo({ id: "p3", caption: null, taken_at: null, distance_to_observation_m: null }),
        ]}
      />
    );
    expect(screen.getByAltText("Meeldauw")).toHaveAttribute("src", "/api/observation-photos/p1/file");
    expect(screen.getAllByText("1 Jun 2026, 10:15")).toHaveLength(2);
    expect(screen.getByText("Taken 13 m from the spot")).toHaveClass("text-muted");
    expect(screen.getByText("Taken 1.4 km from the spot")).toHaveClass("text-warn");
    expect(screen.getByText("No time in photo")).toBeInTheDocument();
    expect(screen.getByText("No position in photo")).toBeInTheDocument();
  });

  it("formats distance and EXIF time without shifting the zone", () => {
    expect(formatDistance(999.6)).toBe("1000 m");
    expect(formatDistance(1000)).toBe("1.0 km");
    expect(formatTaken("2026-12-31T23:59:00")).toBe("31 Dec 2026, 23:59");
  });
});
