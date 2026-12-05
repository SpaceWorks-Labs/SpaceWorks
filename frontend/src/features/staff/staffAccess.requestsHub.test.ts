import { describe, expect, it } from "vitest";
import { getStaffAccess, STAFF_TAB_KEYS, TAB_LABELS } from "./staffAccess";
import { SIDEBAR_SECTIONS, SPACE_MANAGER_SECTIONS, sidebarSections } from "./sidebarSections";
import { staffPathState, staffTabPath } from "./staffTabs";

// DEEP-UX-5 (decision 955): the unified Requests hub is the `decisions` tab. It opens for any action that decides
// one of the hub's types (the server narrows each type to the actions the actor holds) and for the superadmin.
const HUB_ACTIONS = ["accept_request", "reject_request", "issue_request", "return_request", "manage_members", "manage_events",
  "manage_bookings", "manage_machines", "collect_service_request", "work_repairs", "edit_inventory", "view_finance",
  "record_payment", "manage_makerspace", "manage_shop", "manage_donations", "approve_card_designs"];
const tabs = (actions: string[], superadmin = false) => getStaffAccess(actions, superadmin, false).allowedTabs;

describe("Requests hub tab (decisions)", () => {
  it("is a tab key, labelled Requests, while the hardware queue reads Borrow requests", () => {
    expect(STAFF_TAB_KEYS).toContain("decisions");
    expect(TAB_LABELS.decisions).toBe("Requests");
    expect(TAB_LABELS.requests).toBe("Borrow requests");
    expect(Object.entries(TAB_LABELS).filter(([, label]) => label === "Requests").map(([key]) => key)).toEqual(["decisions"]);
  });

  it("opens for each hub action on its own", () => {
    for (const action of HUB_ACTIONS) expect(tabs([action]), action).toContain("decisions");
  });

  it("stays closed for a role that decides nothing (view_inventory only, or no action at all)", () => {
    expect(tabs(["view_inventory"])).not.toContain("decisions");
    expect(tabs(["view_inventory", "manage_qr", "view_audit", "upload_evidence"])).not.toContain("decisions");
    expect(tabs([])).not.toContain("decisions");
  });

  it("opens for the handout-only desk and the fundraising-only role, inside their narrow tab sets", () => {
    const handout = getStaffAccess(["issue_request", "return_request", "upload_evidence"], false, false);
    expect(handout.handoutOnly).toBe(true);
    expect(handout.allowedTabs).toContain("decisions");
    expect(handout.allowedTabs.indexOf("decisions")).toBe(handout.allowedTabs.indexOf("dashboard") + 1);
    expect(tabs(["manage_donations"])).toEqual(expect.arrayContaining(["donations", "decisions"]));
  });

  it("opens for the superadmin inside a chosen space, even on actions that alone would not open it", () => {
    expect(tabs(["view_inventory"], true)).toContain("decisions");
    // Before a space is chosen the superadmin sees only platform pages, so no hub.
    expect(tabs([], true)).not.toContain("decisions");
  });

  it("routes to /admin/decisions and /m/<slug>/admin/decisions and back", () => {
    expect(staffTabPath("decisions", false)).toBe("/admin/decisions");
    expect(staffTabPath("decisions", false, "lab")).toBe("/m/lab/admin/decisions");
    expect(staffPathState("/m/lab/admin/decisions", false)).toMatchObject({ makerspaceSlug: "lab", tab: "decisions" });
    expect(staffPathState("/admin/decisions", false).tab).toBe("decisions");
  });

  it("sits first after Home in Today, in both menus and on the flat desk", () => {
    for (const sections of [SIDEBAR_SECTIONS, SPACE_MANAGER_SECTIONS]) {
      const today = sections.find(section => section.key === "today")!;
      expect(today.tabs.slice(0, 2)).toEqual(["dashboard", "decisions"]);
    }
    const all = [...STAFF_TAB_KEYS];
    for (const spaceManager of [false, true]) {
      const today = sidebarSections(all, "dashboard", undefined, undefined, false, spaceManager).find(section => section.key === "today")!;
      expect(today.items.slice(0, 2).map(item => [item.key, item.label])).toEqual([["dashboard", "Home"], ["decisions", "Requests"]]);
      expect(today.items.find(item => item.key === "requests")?.label).toBe("Borrow requests");
      expect(today.items[1].icon).toBeDefined();
      expect(today.items[1].icon).not.toBe(today.items.find(item => item.key === "requests")?.icon);
    }
    const desk = sidebarSections(["dashboard", "decisions", "requests", "notifications"], "dashboard", undefined, undefined, true)[0];
    expect(desk.items.map(item => item.key)).toEqual(["dashboard", "decisions", "requests", "notifications"]);
  });
});
