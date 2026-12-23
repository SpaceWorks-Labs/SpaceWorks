import { t } from "@lingui/core/macro";
import type { Field } from "./BulkImportHelpers";

/** persona-fx-lending F12: what each importable field means, in the reader's language. */
export function fieldLabel(field: Field): { label: string; hint: string } {
  switch (field) {
    case "name": return { label: t`Item name`, hint: t`Required. A row with an existing name updates that item.` };
    case "total_quantity": return { label: t`Total quantity`, hint: t`How many you own in all.` };
    case "available_quantity": return { label: t`Available now`, hint: t`On the shelf and ready to lend.` };
    case "reserved_quantity": return { label: t`Reserved`, hint: t`Held for accepted requests.` };
    case "issued_quantity": return { label: t`On loan`, hint: t`Out with borrowers right now.` };
    case "damaged_quantity": return { label: t`Damaged`, hint: t`Broken and not lendable.` };
    case "lost_quantity": return { label: t`Lost`, hint: t`Missing and not lendable.` };
    case "needs_fix_quantity": return { label: t`Needs repair`, hint: t`Waiting on the to-be-fixed shelf.` };
    case "description": return { label: t`Description`, hint: t`Shown on the item page.` };
    case "image_key": return { label: t`Image file key`, hint: t`An already uploaded image. Most files leave this empty.` };
    case "tracking_mode": return { label: t`Tracking`, hint: t`"quantity" for counted stock, "individual" for numbered units.` };
    case "is_public": return { label: t`Shown publicly`, hint: t`yes/no (ja/nein). Empty keeps the default: shown.` };
    case "public_self_checkout_enabled": return { label: t`Self-checkout`, hint: t`yes/no. Members may borrow it by scanning its QR.` };
    case "show_public_count": return { label: t`Show the count publicly`, hint: t`yes/no. Otherwise only "Available" or "Limited" is shown.` };
    case "public_availability_mode": return { label: t`Public availability`, hint: t`exact_count, status_only or hidden.` };
    case "storage_location": return { label: t`Storage location`, hint: t`Where it lives. Staff only.` };
    case "category": return { label: t`Category`, hint: t`Created if it does not exist yet.` };
    case "box_code": return { label: t`Container code`, hint: t`The container it is kept in.` };
    case "qr_code": return { label: t`QR label value`, hint: t`An existing printed label to link. Never reassigned.` };
  }
}

/** Stock buckets and image keys are rare in a first import; they sit under "Advanced". */
export const ADVANCED_FIELDS: readonly Field[] = ["reserved_quantity", "issued_quantity", "damaged_quantity", "lost_quantity",
  "needs_fix_quantity", "image_key"];

/** A header-only CSV whose column names the "Match columns" step recognises on its own. */
export function templateCsv(fields: readonly Field[]) {
  return `${fields.filter(field => !ADVANCED_FIELDS.includes(field)).join(",")}\n`;
}
