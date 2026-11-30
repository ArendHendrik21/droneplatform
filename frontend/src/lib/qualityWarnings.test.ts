import { describe, expect, it } from "vitest";
import { describeQualityWarning } from "./qualityWarnings";

describe("describeQualityWarning", () => {
  it("explains the warnings real DJI/XAG exports produce", () => {
    expect(describeQualityWarning("start_time_from_filename_timezone_unverified")).toMatch(/file name/);
    expect(describeQualityWarning("start_time_without_timezone")).toMatch(/without a time zone/);
    expect(describeQualityWarning("application_product_unavailable")).toMatch(/did not name the product/);
    expect(describeQualityWarning("unparseable_application_dosage_value:dosage")).toMatch(/dose/);
  });

  it("falls back to the code itself for an unknown warning", () => {
    expect(describeQualityWarning("something_new")).toBe("something_new");
  });
});
