import { describe, expect, it } from "vitest";
import { apiError } from "../../../lib/api/errors";
import { blockerText, inventoryRefusalText, procurementRefusalText } from "./inventoryRefusals";

/** UX-B 1.0.0: every INV-FLOWS / FIX-INV-3 refusal code reads as plain staff copy, never the raw code. */
describe("inventory refusal copy", () => {
  it.each([
    ["reserved", 2, "2 units are reserved for accepted requests or waitlist offers."],
    ["issued", 1, "1 unit is out on loan."],
    ["damaged", 3, "3 units are marked damaged."],
    ["lost", 1, "1 unit is marked lost."],
    ["needs_fix", 2, "2 units are on the repair shelf."],
    ["consumable", 1, "Consumables are counted, not tracked per unit. Clear the consumable setting first."],
    ["units_not_in_stock", 4, "4 units are not on the shelf."],
    ["open_request", 1, "1 open request includes this item."],
    ["waitlist", 2, "2 members are on the waitlist."],
    ["open_stocktake", 1, "1 stocktake in progress counts this item."],
    ["shop_listing", 2, "2 shop listings draw stock from this item."],
  ])("blocker %s", (code, count, text) => expect(blockerText({ code, count })).toBe(text));

  it("falls back to the server's sentence for an unknown blocker", () => expect(blockerText({ code: "new_thing", detail: "Server says." })).toBe("Server says."));

  it.each([
    ["already_target_mode", /already tracked that way/],
    ["use_conversion_action", /Use "Change to …" beside Tracking mode/],
    ["convert_first", /Convert it to individual units first/],
    ["individual_stock_is_unit_owned", /stock follows its units/],
    ["count_individual_by_unit", /Count this item unit by unit/],
    // FLOW-LEND 1.0.0 codes, wired by UI-EDIT-A (decision 1121).
    ["unit_reserved", /held for an accepted request, so it has to stay on the shelf/],
    ["asset_status_owned_by_loans", /A transfer can.t lend, return or reserve a unit/],
  ])("409 %s", (code, text) => expect(inventoryRefusalText(apiError(409, { code, detail: "raw" }))).toMatch(text));

  it("explains consumable_toggle_blocked (1138b) and names what is out", () => {
    const text = inventoryRefusalText(apiError(409, { code: "consumable_toggle_blocked", detail: "raw", blockers: [{ code: "issued", count: 2 }, { code: "reserved", count: 1 }] }));
    expect(text).toMatch(/can't become a consumable \(or stop being one\) yet\. Return or release that stock first\. 2 units are out on loan\. 1 unit is reserved/);
  });

  it("lists the blockers of conversion_blocked and archive_blocked", () => {
    const blockers = [{ code: "issued", count: 2, detail: "x" }, { code: "waitlist", count: 1, detail: "y" }];
    expect(inventoryRefusalText(apiError(409, { code: "conversion_blocked", detail: "raw", blockers }))).toBe(
      "This can't be converted yet. Resolve these first: 2 units are out on loan. 1 member is on the waitlist.");
    expect(inventoryRefusalText(apiError(409, { code: "archive_blocked", detail: "raw", blockers }))).toBe(
      "This item can't be archived yet. Resolve these first: 2 units are out on loan. 1 member is on the waitlist.");
  });

  it("explains a switched-off Asset units area and a missing edit permission", () => {
    expect(inventoryRefusalText(apiError(404, { code: "module_disabled", module: "asset_units", detail: "Not found." }))).toMatch(/Asset units area/);
    expect(inventoryRefusalText(apiError(403, { detail: "You do not have permission to perform this action." }))).toBe("You don't have permission to change inventory in this space.");
  });

  it("keeps an unrelated refusal's own message", () => expect(inventoryRefusalText(apiError(400, { name: ["Required."] }))).toBe("Required."));
});

describe("procurement refusal copy (FLOW-LEND B2/B3, decision 1153)", () => {
  it.each([
    ["purchase_moved_to_inventory", /already in inventory, so its status can't change/],
    ["purchase_received_status_locked", /can't go back to an earlier status/],
    ["purchase_received_cannot_delete", /received purchase is kept as a record/],
  ])("409 %s", (code, text) => expect(procurementRefusalText(apiError(409, { code, detail: "raw" }))).toMatch(text));
  it("falls back to the inventory copy for other refusals and is empty without an error", () => {
    expect(procurementRefusalText(undefined)).toBeUndefined();
    expect(procurementRefusalText(apiError(409, { code: "unit_reserved", detail: "raw" }))).toMatch(/held for an accepted request/);
  });
});
