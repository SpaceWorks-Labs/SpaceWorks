import { describe, expect, it } from "vitest";
import { apiError } from "../../../../lib/api/errors";
import { staffShopError } from "../staffShopApi";

// UI-EDIT-B (decision 1121): FLOW-MONEY's new product-edit refusals reach staff as plain copy naming the blocker and the
// next step, never the server's code. The server's own `detail` is the fallback only for codes nobody mapped.
describe("shop product edit refusals (FLOW-MONEY)", () => {
  it("link_held: re-pointing a variant while checkouts hold its stock names how many units are held", () => {
    expect(staffShopError(apiError(409, { code: "link_held", detail: "raw", held: 3 })))
      .toBe("3 units are held by checkouts in progress. Wait for them to finish, or cancel them, before changing what this item draws on.");
    expect(staffShopError(apiError(409, { code: "link_held", detail: "raw", held: 1 }))).toMatch(/^1 unit is held by a checkout in progress/);
    expect(staffShopError(apiError(409, { code: "link_held", detail: "raw" }))).toMatch(/^Checkouts in progress hold this item's stock/);
  });

  it("bundle_in_use: changing a kit's parts while bundle orders are open or returnable names the orders", () => {
    expect(staffShopError(apiError(409, { code: "bundle_in_use", detail: "raw", orders: 2 })))
      .toBe("2 orders that took this kit's parts are still open or can still be returned. Change its parts or bundle mode once they are closed.");
    expect(staffShopError(apiError(409, { code: "bundle_in_use", detail: "raw" }))).not.toContain("raw");
  });

  it("link_invalid and a version conflict read in plain words; an unmapped code falls back to the server's detail", () => {
    expect(staffShopError(apiError(400, { code: "link_invalid", detail: "raw" }))).toMatch(/^Sell or count out this item's own stock/);
    expect(staffShopError(apiError(409, { code: "stale_version", detail: "This item changed." })))
      .toMatch(/^Someone changed this while you were editing/);
    expect(staffShopError(apiError(409, { code: "brand_new_code", detail: "Server words." }))).toBe("Server words.");
  });
});
