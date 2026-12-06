import { describe, expect, it } from "vitest";

import type { ShellItem, ShellSection } from "../../components/shell";
import { STAFF_TAB_KEYS } from "./staffAccess";
import { SIDEBAR_LABELS, SIDEBAR_SECTIONS, SPACE_MANAGER_SECTIONS, sidebarSections } from "./sidebarSections";
import { TAB_LABELS } from "./staffTabLabels";

// UX-FIX-2: roles only hide items, never move them. Every tab has ONE heading, whatever the role.
// These serve several areas and are filed under the first area the actor runs (placeSharedTabs): exempt.
const SHARED = ["repairs", "tobuy", "consumables", "warranty"];
const flatten = (items: readonly ShellItem[]): ShellItem[] => items.flatMap(item => [item, ...flatten(item.children ?? [])]);
const homes = (nav: ShellSection[]) => {
  const map = new Map<string, string>();
  for (const section of nav) for (const item of flatten([...section.items, ...section.more ?? []])) map.set(item.key, section.key);
  return map;
};
const all = STAFF_TAB_KEYS.filter(key => key !== "channels");
const generic = homes(sidebarSections(all, "api", undefined, undefined, false, false));
const manager = homes(sidebarSections(all, "api", undefined, undefined, false, true));

describe("one heading per tab for every role", () => {
  it("files every tab under the same heading in the generic and Space Manager menus", () => {
    for (const tab of all.filter(key => !SHARED.includes(key))) {
      if (!generic.has(tab) && !manager.has(tab)) continue;
      const settingsPage = (map: Map<string, string>) => map.get(tab) === "settings";
      expect(settingsPage(generic) === settingsPage(manager) && generic.get(tab) === manager.get(tab), `${tab}: ${generic.get(tab)} vs ${manager.get(tab)}`).toBe(true);
    }
  });

  it("keeps Staff & roles under People, Accountability under Insights and Organized events under Organizations", () => {
    for (const map of [generic, manager]) {
      expect(map.get("users")).toBe("people");
      expect(map.get("accountability")).toBe("insights");
      expect(map.get("organized")).toBe("organizations");
    }
  });

  it("lists every tab exactly once in both definitions", () => {
    for (const sections of [SIDEBAR_SECTIONS, SPACE_MANAGER_SECTIONS]) {
      const tabs = sections.filter(section => !section.key.startsWith("platform")).flatMap(section => [...section.tabs, ...section.more ?? []]);
      expect(new Set(tabs).size).toBe(tabs.length);
    }
  });

  it("uses one name per page: only Home and Items differ between the menu and TAB_LABELS", () => {
    expect(Object.keys(SIDEBAR_LABELS).sort()).toEqual(["dashboard", "inventory"]);
    expect(TAB_LABELS.handover).toBe("Pickups");
    expect(TAB_LABELS["organization-analytics"]).toBe("Organization analytics");
    expect(TAB_LABELS.channels).toBe("My notification channels");
  });

  it("names the People heading after the Membership area when the membership module is on (P3-2)", () => {
    for (const spaceManager of [false, true]) {
      const label = (membershipOn: boolean) => sidebarSections(["users", "members", "cards"], "members", undefined, undefined, false, spaceManager, membershipOn)
        .find(section => section.key === "people")?.label;
      expect(label(false)).toBe("People");
      expect(label(true)).toBe("People & membership");
    }
  });

  it("gives the platform menu one Platform heading instead of nine one-item headings", () => {
    const nav = sidebarSections(["platform-dashboard", "platform-spaces", "platform-inbox", "platform"], "platform");
    expect(nav.filter(section => section.key.startsWith("platform"))).toHaveLength(1);
    expect(nav[0].label).toBe("Platform");
  });
});
