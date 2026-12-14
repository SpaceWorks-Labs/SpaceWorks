/** Decisions 1092 + 1094 (UX-B 1.0.0): the inventory edit matrix per single-family custom role. The families come
 *  from the shared, catalogue-derived `test/rbacActionFamilies` (its drift guard fails on a new action); the console
 *  navigation per family is pinned in `staffAccess.families.test.ts`. This file pins inventory reach: who may view,
 *  who may edit, and that every other family gets nothing in inventory. The panel half (controls shown read-only
 *  versus editable for the flag computed here) is in `panels/InventoryConversion.matrix.test.tsx`. */
import { describe, expect, it } from "vitest";
import { ACTION_FAMILIES, familyRole, type ActionFamily } from "../../test/rbacActionFamilies";
import { getStaffAccess } from "./staffAccess";

const INVENTORY_TABS = ["requests", "direct", "inventory", "needsfix", "categories", "stocktake", "containers", "qr", "scanner", "transfers", "bulk", "ledger"];
const EDIT_ONLY_TABS = ["needsfix", "categories", "bulk", "stocktake", "transfers"];
const families = Object.keys(ACTION_FAMILIES) as ActionFamily[];
// The makerspace family reaches inventory only through what manage_makerspace implies; it implies no inventory action.
const outsiders = families.filter(family => family !== "inventory");

describe("inventory edit matrix by action family (decisions 1092, 1094)", () => {
  it.each(outsiders)("a role holding only the %s family gets nothing in inventory: no tab, no view, no edit", family => {
    const access = getStaffAccess(familyRole(family), false, false);
    expect(access.canViewInventory).toBe(false);
    expect(access.canEditInventory).toBe(false);
    expect(access.allowedTabs.filter(tab => INVENTORY_TABS.includes(tab))).toEqual([]);
  });

  it("the inventory family opens the whole lending area and may edit", () => {
    const access = getStaffAccess(familyRole("inventory"), false, false);
    expect(access.canEditInventory).toBe(true);
    for (const tab of INVENTORY_TABS) expect(access.allowedTabs).toContain(tab);
  });

  it("view-only inventory reaches the catalogue read-only and never an edit-only tab", () => {
    const access = getStaffAccess(["view_inventory"], false, false);
    expect(access.canEditInventory).toBe(false);
    expect(access.allowedTabs).toContain("inventory");
    for (const tab of EDIT_ONLY_TABS) expect(access.allowedTabs).not.toContain(tab);
  });

  it.each(["manage_qr", "issue_direct_loan"])("includes inventory reads for a standalone %s grant", (action) => {
    const access = getStaffAccess([action], false, false);
    expect(access.canViewInventory).toBe(true);
    expect(access.canEditInventory).toBe(false);
  });

  it("the handover desk never reaches catalogue editing, conversion, archive or adjustment", () => {
    const access = getStaffAccess(["view_inventory", "assign_box", "issue_request", "issue_direct_loan", "return_request", "upload_evidence"], false, false);
    expect(access.handoutOnly).toBe(true);
    expect(access.canEditInventory).toBe(false);
    for (const tab of EDIT_ONLY_TABS) expect(access.allowedTabs).not.toContain(tab);
  });
});
