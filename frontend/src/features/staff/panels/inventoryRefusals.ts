import { plural, t } from "@lingui/core/macro";
import { StructuredApiError, isSurfaceOff } from "../../../lib/api/errors";

/** INV-FLOWS / FIX-INV-3 refusal codes, in plain staff language (UX-B 1.0.0). The server's own `detail` is the fallback. */
export type InventoryBlocker = { code: string; detail?: string; count?: number };

export function blockerText(blocker: InventoryBlocker): string {
  const n = blocker.count ?? 1;
  switch (blocker.code) {
    case "reserved": return plural(n, { one: "# unit is reserved for an accepted request or a waitlist offer.", other: "# units are reserved for accepted requests or waitlist offers." });
    case "issued": return plural(n, { one: "# unit is out on loan.", other: "# units are out on loan." });
    case "damaged": return plural(n, { one: "# unit is marked damaged.", other: "# units are marked damaged." });
    case "lost": return plural(n, { one: "# unit is marked lost.", other: "# units are marked lost." });
    case "needs_fix": return plural(n, { one: "# unit is on the repair shelf.", other: "# units are on the repair shelf." });
    case "consumable": return t`Consumables are counted, not tracked per unit. Clear the consumable setting first.`;
    case "units_not_in_stock": return plural(n, { one: "# unit is not on the shelf.", other: "# units are not on the shelf." });
    case "open_request": return plural(n, { one: "# open request includes this item.", other: "# open requests include this item." });
    case "waitlist": return plural(n, { one: "# member is on the waitlist.", other: "# members are on the waitlist." });
    case "open_stocktake": return plural(n, { one: "# stocktake in progress counts this item.", other: "# stocktakes in progress count this item." });
    case "shop_listing": return plural(n, { one: "# shop listing draws stock from this item.", other: "# shop listings draw stock from this item." });
    default: return blocker.detail ?? t`Something else is using this item.`;
  }
}

export function refusalBlockers(error: unknown): InventoryBlocker[] {
  if (!(error instanceof StructuredApiError) || error.status !== 409) return [];
  const rows = error.body.blockers;
  return Array.isArray(rows) ? rows.filter((row): row is InventoryBlocker => Boolean(row) && typeof row === "object" && typeof (row as InventoryBlocker).code === "string") : [];
}

/** One sentence for an inventory write that the server refused; undefined when there is no error. */
export function inventoryRefusalText(error: unknown): string | undefined {
  if (!error) return undefined;
  if (isSurfaceOff(error)) return t`Individual units need the Asset units area. A Space Manager can switch it on under Areas & add-ons.`;
  if (!(error instanceof StructuredApiError)) return error instanceof Error ? error.message : t`Something went wrong.`;
  const blockers = refusalBlockers(error).map(blockerText).join(" ");
  switch (error.code) {
    case "stale_count": return t`The stock changed. The new numbers are shown; check and try again.`;
    case "conversion_blocked": return t`This can't be converted yet. Resolve these first: ${blockers}`;
    case "archive_blocked": return t`This item can't be archived yet. Resolve these first: ${blockers}`;
    case "already_target_mode": return t`This item is already tracked that way. The page has been refreshed.`;
    case "use_conversion_action": return t`Tracking can't be changed by editing the item. Use "Change to …" beside Tracking mode.`;
    // FLOW-LEND 1138(b): flipping "consumable" while stock is out would strand the open loan or reservation.
    case "consumable_toggle_blocked": return `${t`This item has stock out on loan or held for a request, so it can't become a consumable (or stop being one) yet. Return or release that stock first.`}${blockers ? ` ${blockers}` : ""}`;
    case "convert_first": return t`This item is counted, not tracked per unit. Convert it to individual units first, then create unit labels.`;
    case "individual_stock_is_unit_owned": return t`This item's stock follows its units. Change a unit's status instead of adjusting counts.`;
    case "count_individual_by_unit": return t`Count this item unit by unit: choose "Asset" as the count type and scan or pick each unit.`;
    // FLOW-LEND 1.0.0 (wired by UI-EDIT-A): a unit move that would take away a held unit, and a transfer that tries to
    // issue, return or reserve a unit outside the loan workflow.
    case "unit_reserved": return t`This unit is being held for an accepted request, so it has to stay on the shelf. Choose another unit, or hand the request over first.`;
    case "asset_has_open_maintenance": return t`Close the unit’s open work orders and repair issues before moving it to another space.`;
    case "asset_status_owned_by_loans": return t`A transfer can't lend, return or reserve a unit. Use the request or handout desk for that, and transfer only units on the shelf.`;
  }
  if (error.status === 403) return t`You don't have permission to change inventory in this space.`;
  return error.message;
}

export function inventoryArchiveMessage(item: { reserved_quantity: number; issued_quantity: number }) {
  const { reserved_quantity, issued_quantity } = item;
  const blockers = [
    reserved_quantity > 0 ? blockerText({ code: "reserved", count: reserved_quantity }) : "",
    issued_quantity > 0 ? blockerText({ code: "issued", count: issued_quantity }) : "",
  ].filter(Boolean);
  return blockers.length
    ? `${blockers.join(" ")} ${t`Return or release this stock before archiving.`}`
    : t`It leaves the catalogue and can no longer be requested. You can bring it back from the Archived tab.`;
}

/** FLOW-LEND B2/B3 (decision 1153): a purchase that is settled in inventory, or received, is a record, not a draft. */
export function procurementRefusalText(error: unknown): string | undefined {
  if (!error) return undefined;
  if (error instanceof StructuredApiError && error.status === 409) {
    if (error.code === "purchase_moved_to_inventory") return t`This purchase is already in inventory, so its status can't change. To correct stock, adjust the item in Inventory instead.`;
    if (error.code === "purchase_received_status_locked") return t`This purchase was already received, so it can't go back to an earlier status. Choose Received or Cancelled.`;
    if (error.code === "purchase_received_cannot_delete") return t`A received purchase is kept as a record, with its receipts, so it can't be deleted. Leave it in Received, or adjust the item in Inventory if the stock is wrong.`;
  }
  return inventoryRefusalText(error);
}
