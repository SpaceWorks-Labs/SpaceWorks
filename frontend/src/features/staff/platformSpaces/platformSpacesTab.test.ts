import { describe, expect, it } from "vitest";
import { getStaffAccess } from "../staffAccess";
import { sidebarSections } from "../sidebarSections";
import { staffTabPath } from "../staffTabs";

describe("the Spaces platform tab", () => {
  it("belongs to the superadmin only, and never on a single-tenant deployment", () => {
    expect(getStaffAccess([], true, false).allowedTabs).toContain("platform-spaces");
    expect(getStaffAccess(["manage_makerspace"], true, false).allowedTabs).toContain("platform-spaces");
    expect(getStaffAccess([], true, true).allowedTabs).not.toContain("platform-spaces");
    expect(getStaffAccess(["manage_makerspace"], false, false).allowedTabs).not.toContain("platform-spaces");
  });

  it("is a global tab next to the platform dashboard", () => {
    expect(staffTabPath("platform-spaces", false, "north-lab")).toBe("/admin/platform-spaces");
    const nav = sidebarSections(["platform-dashboard", "platform-spaces", "platform"], "platform-spaces");
    // SA-4 (decision 285): one heading per /control/ group, named as there.
    // UX-FIX-2: one "Platform" heading holds every platform page (no heading repeats its single link).
    const platform = nav.find(section => section.key === "platform");
    expect(platform?.label).toBe("Platform");
    expect(platform?.items.map(item => item.key)).toEqual(["platform-dashboard", "platform-spaces", "platform"]);
    expect(platform?.items[1].label).toBe("Spaces");
  });
});
