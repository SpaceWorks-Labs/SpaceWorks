import { expect, it } from "vitest";
import { safeDecodeURIComponent, safeExternalUrl } from "./urlSafety";

it("preserves a malformed fragment and decodes a valid fragment", () => {
  expect(safeDecodeURIComponent("%E0%A4%A")).toBe("%E0%A4%A");
  expect(safeDecodeURIComponent("power%20tools")).toBe("power tools");
});

it("allows secure checkout addresses without embedded credentials", () => {
  expect(safeExternalUrl("https://payments.test/checkout")).toBe("https://payments.test/checkout");
  expect(safeExternalUrl("http://payments.test/checkout")).toBeNull();
  expect(safeExternalUrl("https://name@payments.test/checkout")).toBeNull();
  expect(safeExternalUrl("https://other.test/checkout", { allow: ["payments.test"] })).toBeNull();
});
