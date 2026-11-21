import { describe, expect, it } from "vitest";
import { parseLatLon } from "./coordinates";

describe("parseLatLon", () => {
  it("reads latitude first, as map apps copy it", () => {
    expect(parseLatLon("52.54800, 5.73500")).toEqual({ latitude: 52.548, longitude: 5.735 });
    expect(parseLatLon(" 52.548 5.735 ")).toEqual({ latitude: 52.548, longitude: 5.735 });
    expect(parseLatLon("52,548; 5,735")).toEqual({ latitude: 52.548, longitude: 5.735 });
  });

  it("refuses what is not a coordinate pair", () => {
    expect(parseLatLon("")).toBeNull();
    expect(parseLatLon("Dronten")).toBeNull();
    expect(parseLatLon("52.5, 5.7, 3")).toBeNull();
    expect(parseLatLon("95, 5")).toBeNull();
  });
});
