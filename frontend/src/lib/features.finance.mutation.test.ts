import { describe, expect, it } from "vitest";

import { FEATURE_DEFINITIONS, capabilityOn } from "./features";

// Mutation pin (decision 550): finance.sponsors reads on only while the finance.donations master is stored too.
const sponsorsDefinition = FEATURE_DEFINITIONS.find(feature => feature.key === "finance.sponsors");

describe("capabilityOn finance.sponsors under the finance.donations master", () => {
  const modules: string[] = [];
  it("is off while donations is not stored, and the stored sponsors choice is untouched", () => {
    const stored = { enabled_modules: modules, enabled_features: ["finance.sponsors"] };
    expect(capabilityOn(stored, "finance.sponsors")).toBe(false);
    expect(stored.enabled_features).toEqual(["finance.sponsors"]);
  });
  it("is on when both are stored (sponsors has no parent module)", () => {
    expect(sponsorsDefinition?.parent_module).toBeNull();
    expect(capabilityOn({ enabled_modules: modules, enabled_features: ["finance.sponsors", "finance.donations"] }, "finance.sponsors")).toBe(true);
    expect(capabilityOn({ enabled_features: ["finance.donations", "finance.sponsors"] }, "finance.sponsors")).toBe(true);
  });
  it("donations alone does not turn sponsors on, and donations itself needs only its own storage", () => {
    expect(capabilityOn({ enabled_modules: modules, enabled_features: ["finance.donations"] }, "finance.sponsors")).toBe(false);
    expect(capabilityOn({ enabled_modules: modules, enabled_features: ["finance.donations"] }, "finance.donations")).toBe(true);
    expect(capabilityOn({ enabled_modules: modules, enabled_features: ["finance.sponsors"] }, "finance.donations")).toBe(false);
  });
  it("the master gate applies to sponsors only: another stored key stays on without donations", () => {
    expect(capabilityOn({ enabled_modules: modules, enabled_features: ["finance.recurring_donations"] }, "finance.recurring_donations")).toBe(true);
    expect(capabilityOn({ enabled_modules: modules, enabled_features: ["finance.sponsors_other"] }, "finance.sponsors_other")).toBe(true);
  });
});
