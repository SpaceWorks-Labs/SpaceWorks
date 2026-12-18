import { describe, expect, it } from "vitest";

import { ACTION_FAMILIES, familyRole, type ActionFamily } from "../../test/rbacActionFamilies";
import { getStaffAccess } from "./staffAccess";
import { sidebarSections } from "./sidebarSections";

// Decision 1094: navigation per single-family custom role, enumerated from the action catalogue.
// Each family owns console tabs no other family may open; a role sees another family's tab only
// when its own grant implies an action of that family (rbac IMPLIED_ACTIONS, e.g. manage_members
// implies manage_member_cards, so the members role also opens Member cards).
const AREA_TABS: Record<ActionFamily, string[]> = {
  inventory: ["inventory", "needsfix", "categories", "stocktake", "bulk", "containers", "qr", "requests", "direct", "ledger"],
  machines: ["machines", "handover"],
  maintenance: [],
  events: ["events"],
  bookings: ["bookings"],
  shop: ["shop"],
  money: [],
  donations: ["donations"],
  members: ["members"],
  cards: ["cards"],
  devices: ["devices"],
  reports: [],
  makerspace: ["settings", "users", "security", "modules", "exports", "backups", "usage", "email-logs"],
};
/** Tabs a family may open in another family's area by design: finance staff read donations (decision 242(m)). */
const ALSO_OPENS: Partial<Record<ActionFamily, string[]>> = { money: ["donations"] };
const PLATFORM_TABS = ["platform", "platform-dashboard", "platform-spaces", "platform-access", "platform-security", "platform-data", "migration"];

const families = Object.keys(ACTION_FAMILIES) as ActionFamily[];
const reached = (actions: readonly string[]) => families.filter(family => ACTION_FAMILIES[family].some(action => actions.includes(action)));

describe("console navigation per single-family custom role (decision 1094)", () => {
  it("has a tab expectation for every family in the catalogue", () => {
    expect(Object.keys(AREA_TABS).sort()).toEqual([...families].sort());
  });

  it.each(families)("%s opens no other family's area and no platform page", family => {
    const actions = familyRole(family);
    const tabs = getStaffAccess(actions, false, false).allowedTabs;
    const own = reached(actions);
    for (const other of families.filter(candidate => !own.includes(candidate))) {
      for (const tab of AREA_TABS[other].filter(tab => !(ALSO_OPENS[family] ?? []).includes(tab))) {
        expect(tabs, `${family} opens ${other}'s ${tab}`).not.toContain(tab);
      }
    }
    for (const tab of PLATFORM_TABS) expect(tabs).not.toContain(tab);
  });

  it.each(families)("%s gets a non-empty console whose sidebar links only to allowed tabs", family => {
    const tabs = getStaffAccess(familyRole(family), false, false).allowedTabs;
    expect(tabs.length).toBeGreaterThan(0);
    const linked = sidebarSections(tabs, tabs[0], undefined, undefined, false, true).flatMap(section => section.items.map(item => item.key));
    for (const key of linked.filter(key => !key.endsWith("-family"))) expect(tabs, `${family} sidebar links ${key}`).toContain(key);
  });
});
