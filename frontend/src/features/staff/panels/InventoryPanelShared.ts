import { t } from "@lingui/core/macro";
import { formatLocale } from "../../../lib/format";
import { readTypedNumber, typedNumberOrNaN } from "../../../lib/typedNumber";
import type { Product } from "./shared";
import type { KitComponent } from "../../inventory/KitChecklist";

type MasterData = { manufacturer?: string; model?: string; sku?: string; barcode?: string; supplier?: string;
  reorder_point?: number; reorder_quantity?: number; kit_components?: KitComponent[] };

export type AdminProduct = Product & MasterData & {
  updated_at?: string;
  borrowing_terms?: string;
  reserved_quantity: number;
  needs_fix_quantity: number;
  storage_location: string;
  show_public_count: boolean;
  public_availability_mode: string;
  is_archived: boolean;
  is_consumable?: boolean;
  public_show_expected_back?: boolean;
  /** Decision 221b: lendable only within an event context. */
  event_only?: boolean;
};
export type ItemForm = {
  manufacturer: string; model: string; sku: string; barcode: string; supplier: string;
  reorder_point: string; reorder_quantity: string; kit_components?: KitComponent[];
  name: string; tracking_mode: string; category: string; description: string; borrowing_terms: string; total_quantity: string; available_quantity: string;
  storage_location: string; is_public: boolean; public_self_checkout_enabled: boolean; show_public_count: boolean; public_availability_mode: string;
  // Lane L12: present only once the product payload carries them (or the editor sets them), so they are sent only then.
  is_consumable?: boolean; public_show_expected_back?: boolean; event_only?: boolean;
};
export type AdjustmentForm = { delta_available: string; delta_damaged: string; delta_lost: string; reason: string };
export type InventoryAssetRow = { id: number; asset_tag: string; serial_number: string; status: string; box: number | null; box_label: string | null; qr_code_id: number | null; qr_payload: string | null; notes: string; public_self_checkout_enabled: boolean };
export type Actor = { username: string; role: string };
export type LendingHistoryEntry = { id: number; request_id?: number; requester_id?: number | null; username: string; issued_at: string; quantity: number; accepted_by: Actor | null; issued_by: Actor | null };
export type LendingHistoryResponse = { product_id: number; last_borrower: LendingHistoryEntry | null; recent: LendingHistoryEntry[]; count?: number };
export type QrHistoryEntry = { id: string; source: string; context: string; actor: number | null; created_at: string };
export type QrHistoryResponse = { product?: number; asset?: number; scans: QrHistoryEntry[] };

export const emptyForm: ItemForm = {
  manufacturer: "", model: "", sku: "", barcode: "", supplier: "", reorder_point: "0", reorder_quantity: "0",
  name: "", tracking_mode: "quantity", category: "", description: "", borrowing_terms: "", total_quantity: "1", available_quantity: "1",
  storage_location: "", is_public: true, public_self_checkout_enabled: false, show_public_count: false, public_availability_mode: "status_only",
};
export const emptyAdjust: AdjustmentForm = { delta_available: "0", delta_damaged: "0", delta_lost: "0", reason: "" };

export function payloadFromForm(form: ItemForm, includeQuantities: boolean) {
  return {
    // Decision 1091: tracking mode is set at creation only; an existing item changes it through convert-tracking.
    name: form.name.trim(), ...(includeQuantities ? { tracking_mode: form.tracking_mode } : {}), category: form.category ? Number(form.category) : null, description: form.description,
    borrowing_terms: form.borrowing_terms, storage_location: form.storage_location, is_public: form.is_public, public_self_checkout_enabled: form.public_self_checkout_enabled,
    show_public_count: form.show_public_count, public_availability_mode: form.public_availability_mode,
    manufacturer: form.manufacturer.trim(), model: form.model.trim(), sku: form.sku.trim(), barcode: form.barcode.trim(),
    supplier: form.supplier.trim(), reorder_point: typedNumberOrNaN(form.reorder_point), reorder_quantity: typedNumberOrNaN(form.reorder_quantity),
    ...(form.kit_components !== undefined ? { kit_components: form.kit_components } : {}),
    ...(form.is_consumable !== undefined ? { is_consumable: form.is_consumable } : {}),
    ...(form.public_show_expected_back !== undefined ? { public_show_expected_back: form.public_show_expected_back } : {}),
    ...(form.event_only !== undefined ? { event_only: form.event_only } : {}),
    ...(includeQuantities ? { total_quantity: typedNumberOrNaN(form.total_quantity), available_quantity: typedNumberOrNaN(form.available_quantity) } : {}),
  };
}

type CountKey = "reorder_point" | "reorder_quantity" | "total_quantity" | "available_quantity";
/** r4 F4 (decision 2326): an emptied or unreadable count is named at its box and stops the save; it is never sent as 0. */
export function countProblems(form: ItemForm, includeQuantities: boolean): Partial<Record<CountKey, string>> {
  const keys: CountKey[] = ["reorder_point", "reorder_quantity", ...(includeQuantities ? ["total_quantity", "available_quantity"] as const : [])];
  return Object.fromEntries(keys.flatMap(key => {
    const read = readTypedNumber(form[key]);
    return read.state === "empty" ? [[key, t`Enter a number. Use 0 for none.`]] : read.state === "unreadable" ? [[key, t`Enter a whole number of 0 or more.`]] : [];
  }));
}

/** A blank box is "no change"; one that is not a clear whole number stops the adjustment (line-web-04b r6). */
export const adjustUnreadable = (form: AdjustmentForm) =>
  [form.delta_available, form.delta_damaged, form.delta_lost].some(text => readTypedNumber(text, 0, "en-US").state === "unreadable");

export function adjustPayload(form: AdjustmentForm) {
  const change = (text: string) => text.trim() ? typedNumberOrNaN(text, 0, "en-US") : 0;
  return { delta_available: change(form.delta_available), delta_damaged: change(form.delta_damaged), delta_lost: change(form.delta_lost), reason: form.reason.trim() };
}

export function itemChanges(form: ItemForm, original: ItemForm) {
  const baseline = payloadFromForm(original, false);
  return Object.fromEntries(Object.entries(payloadFromForm(form, false))
    .filter(([key, value]) => JSON.stringify(value) !== JSON.stringify(baseline[key as keyof typeof baseline])));
}

export function formFromProduct(product: AdminProduct, kitEnabled = false): ItemForm {
  return { name: product.name, tracking_mode: product.tracking_mode, category: product.category ? String(product.category) : "", description: product.description, total_quantity: String(product.total_quantity), available_quantity: String(product.available_quantity), storage_location: product.storage_location ?? "", is_public: product.is_public, public_self_checkout_enabled: product.public_self_checkout_enabled, show_public_count: product.show_public_count, public_availability_mode: product.public_availability_mode,
    borrowing_terms: product.borrowing_terms ?? "", manufacturer: product.manufacturer ?? "", model: product.model ?? "", sku: product.sku ?? "", barcode: product.barcode ?? "",
    supplier: product.supplier ?? "", reorder_point: String(product.reorder_point ?? 0), reorder_quantity: String(product.reorder_quantity ?? 0),
    is_consumable: product.is_consumable, public_show_expected_back: product.public_show_expected_back, event_only: product.event_only,
    ...(kitEnabled ? { kit_components: product.kit_components ?? [] } : {}) };
}

/**
 * The item moved on while an edit was open. Returns the snapshot and form to continue from, or null when a field the
 * person is editing was changed as well (or the copy is older): then the server's version check must still refuse.
 */
export function rebaseEdit(snapshot: AdminProduct, updated: AdminProduct, form: ItemForm, kitEnabled: boolean) {
  if (updated.id !== snapshot.id || !updated.updated_at || Date.parse(updated.updated_at) < Date.parse(snapshot.updated_at ?? "")) return null;
  const before = formFromProduct(snapshot, kitEnabled), after = formFromProduct(updated, kitEnabled);
  const theirs = Object.keys(itemChanges(after, before)) as (keyof ItemForm)[];
  const mine = itemChanges(form, before);
  if (theirs.some(key => key in mine)) return null;
  return { snapshot: updated, form: { ...form, ...Object.fromEntries(theirs.map(key => [key, after[key]])) } as ItemForm, changed: theirs.length > 0 };
}

export function defaultToBuyQuantity(product: AdminProduct) {
  const target = Math.ceil(product.total_quantity * 0.2) + 1;
  return String(Math.max(1, target - product.available_quantity));
}

export function formatActor(actor: Actor) {
  return actor.role ? `${actor.username} (${actor.role})` : actor.username;
}

export function humanize(value: string) {
  return value.replace(/_/g, " ").replace(/^\w/, (match) => match.toUpperCase());
}

/** Translated wording for an `Asset.Status` value (and "archived" for an archived item). */
export function assetStatusLabel(status: string) {
  switch (status) {
    case "available": return t`Available`;
    case "reserved": return t`Reserved`;
    case "issued": return t`Issued`;
    case "damaged": return t`Damaged`;
    case "lost": return t`Lost`;
    case "retired": return t`Retired`;
    case "maintenance": return t`Maintenance`;
    case "archived": return t`Archived`;
    default: return humanize(status);
  }
}

/** Translated wording for a QR scan `context`. */
export function scanContextLabel(context: string) {
  switch (context) {
    case "issue": return t`Issue`;
    case "return": return t`Return`;
    case "inventory_check": return t`Inventory check`;
    case "reassignment": return t`Reassignment`;
    case "scanner_lookup": return t`Scanner lookup`;
    case "member_lookup": return t`Member card lookup`;
    default: return humanize(context);
  }
}

export function formatDate(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString(formatLocale());
}
