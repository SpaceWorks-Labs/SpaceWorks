import { describe, expect, it } from "vitest";
import { MEMBERSHIP_ONLY_TABS, isOrganizationDerived, spaceRoleLabel, switcherLabel, tabsForSpaceAuthority, workLandingTab } from "./spaceAuthority";

const org = { source: "organization" as const, role_name: "Acme Collective", role_names: [] as string[] };
const local = { source: "membership" as const, role_name: "Inventory Manager", role_names: ["Inventory Manager", "Event Manager"] };

describe("space authority (UI-TENANCY)", () => {
  it("P1-1 drops only the membership-only pages for an organization-derived entry", () => {
    const tabs = ["dashboard", "decisions", "notifications", "schedule", "inventory", "consumables", "reports"];
    expect(tabsForSpaceAuthority(tabs, org)).toEqual(["notifications", "inventory", "reports"]);
    expect(tabsForSpaceAuthority(tabs, local)).toEqual(tabs);
    expect(tabsForSpaceAuthority(tabs, undefined)).toEqual(tabs);
    // DEEP-UX-5: the Requests hub resolves the space through scope_by_makerspace too (404 for org-derived).
    expect(MEMBERSHIP_ONLY_TABS).toEqual(["dashboard", "decisions", "schedule", "consumables"]);
    // With no dashboard, an org-derived staffer must not land on the hub it would be refused.
    expect(workLandingTab(tabsForSpaceAuthority(["decisions", "notifications", "inventory"], org))).toBe("inventory");
  });
  it("only `source: organization` counts as organization-derived", () => {
    expect(isOrganizationDerived(org)).toBe(true);
    expect(isOrganizationDerived(local)).toBe(false);
    expect(isOrganizationDerived(null)).toBe(false);
  });
  it("P2-1 says organization access instead of passing the organization off as a role", () => {
    expect(spaceRoleLabel(org)).toBe("Acme Collective (organization access)");
    expect(spaceRoleLabel({ ...org, role_name: "" })).toBe("Organization access");
    expect(spaceRoleLabel(local)).toBe("Inventory Manager + Event Manager");
    expect(spaceRoleLabel({ source: "membership", role_name: "Member", role_names: [] })).toBe("Member");
    expect(spaceRoleLabel(undefined)).toBeUndefined();
  });
  it("lands an organization-derived staffer on work, never the personal inbox", () => {
    expect(workLandingTab(["usage", "notifications", "channels", "inventory", "reports"])).toBe("inventory");
    expect(workLandingTab(["notifications", "channels"])).toBeUndefined();
  });
  it("P2-3 switcher entries carry the role and mark the open space", () => {
    expect(switcherLabel("Lab", "Space Manager", true)).toBe("Lab · Space Manager (current)");
    expect(switcherLabel("Lab", undefined, false)).toBe("Lab");
  });
});
