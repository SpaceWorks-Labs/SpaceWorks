import { t } from "@lingui/core/macro";
import { currencyExponent, minorToDecimal } from "../../../lib/money";
import { fromPairs, toPairs } from "./ShopOptionsEditor";
import { keepTyped } from "../../../lib/keepTyped";
import { parseIntegerDraft } from "../../../lib/integerDraft";
import { readTypedNumber, typedNumberOrNaN } from "../../../lib/typedNumber";
import type { ShopAccess } from "./shopAccess";
import { validShopAmount, type ProductDraft, type ShopProduct } from "./staffShopApi";
import { blankVariant, type VariantRow } from "./ShopVariantsEditor";
import type { BundlePart } from "./ShopBundleParts";

/** The form's local model: strings for typed inputs, tax as a percent, variants with stable React keys. */
export type ProductForm = {
  name: string; kind: ProductDraft["kind"]; category: string; unit: string; description: string; is_public: boolean; is_active: boolean;
  sort_order: number; max_per_order: string; members_only: boolean; show_exact_stock: boolean; tax_percent: string; hsn_code: string; bundle_mode: boolean;
  variants: VariantRow[]; parts: BundlePart[];
};

export const KIND_LABELS: Record<ProductDraft["kind"], string> = { consumable: t`Consumable`, kit: t`Kit`, merch: t`Merchandise`, other: t`Other` };

function variantPrice(price: string, exponent: number | undefined): string {
  const [whole, fraction] = price.split(".");
  if (exponent === undefined || fraction === undefined) return price;
  const digits = fraction.slice(0, Math.max(exponent, fraction.replace(/0+$/, "").length));
  return digits ? `${whole}.${digits}` : whole;
}

export function formFromProduct(product?: ShopProduct, currency?: string): ProductForm {
  if (!product) return { name: "", kind: "merch", category: "", unit: "", description: "", is_public: true, is_active: true, sort_order: 0, max_per_order: "",
    members_only: false, show_exact_stock: false, tax_percent: "", hsn_code: "", bundle_mode: false, variants: [blankVariant()], parts: [] };
  const exponent = currency === undefined ? undefined : currencyExponent(currency);
  return {
    name: product.name, kind: product.kind ?? "other", category: product.category ?? "", unit: product.unit ?? "",
    description: product.description ?? "", is_public: product.is_public ?? true, is_active: product.is_active ?? true,
    sort_order: product.sort_order ?? 0, max_per_order: product.max_per_order ? String(product.max_per_order) : "", members_only: product.members_only ?? false,
    show_exact_stock: product.show_exact_stock ?? false,
    tax_percent: product.tax_rate_bps === null || product.tax_rate_bps === undefined ? "" : String(product.tax_rate_bps / 100),
    hsn_code: product.hsn_code ?? "", bundle_mode: product.bundle_mode ?? false,
    variants: (product.variants ?? []).filter(variant => !variant.archived_at).map(variant => ({
      key: `v${variant.id}`, id: variant.id, name: variant.name ?? "", sku: variant.sku ?? "",
      price: variantPrice(variant.price, exponent),
      reorder_point: variant.reorder_point ?? 0, sort_order: variant.sort_order ?? 0, linked_product_id: variant.linked_product_id ? String(variant.linked_product_id) : "",
      is_active: variant.is_active ?? true, options: toPairs(variant.options), on_hand: variant.on_hand, available: variant.available })),
    parts: product.components.map(part => ({ variant_id: Number(part.variant_id), quantity: Number(part.quantity) || 1 })),
  };
}

/**
 * The form after a save, when someone kept typing while it ran (screens-04 L3). Fields and rows still as sent take the
 * server's values; later text stays. A new row gets the id it was saved under, so a second save does not add it twice.
 */
export function keepTypedProduct(current: ProductForm, sent: ProductForm, answer: ProductForm): ProductForm {
  if (JSON.stringify(current) === JSON.stringify(sent)) return answer;
  const fresh = answer.variants.filter(row => !sent.variants.some(before => before.id === row.id)).sort((a, b) => (a.id ?? 0) - (b.id ?? 0));
  const savedAs = new Map(sent.variants.map(row => {
    if (row.id !== undefined) return [row.key, answer.variants.find(after => after.id === row.id)] as const;
    const at = fresh.findIndex(after => after.name === (row.name.trim() || "Standard"));
    return [row.key, at < 0 ? undefined : fresh.splice(at, 1)[0]] as const;
  }));
  const rows = current.variants.map(row => {
    const before = sent.variants.find(other => other.key === row.key);
    const after = savedAs.get(row.key);
    return before && after ? keepTyped(row, before, { ...after, key: row.key }) : row;
  });
  // A new row removed while it was being saved exists now: show it, so it can be archived. An archived one stays gone.
  const saved = sent.variants.filter(row => row.id === undefined && !current.variants.some(other => other.key === row.key))
    .flatMap(row => savedAs.get(row.key) ?? []);
  return { ...keepTyped(current, sent, answer), variants: [...rows, ...saved, ...fresh] };
}

/** Only switched-on features are written, so turning a feature off never silently clears its stored values. */
export function draftFromForm(form: ProductForm, access: ShopAccess): Partial<ProductDraft> {
  const { features } = access;
  return {
    name: form.name.trim(), kind: form.kind, category: form.category.trim(), unit: form.unit.trim(), description: form.description,
    is_public: form.is_public, is_active: form.is_active, sort_order: form.sort_order,
    ...(features.orderLimits ? { max_per_order: form.max_per_order.trim() ? parseIntegerDraft(form.max_per_order, 1).value : null } : {}),
    ...(features.memberPrices ? { members_only: form.members_only } : {}),
    ...(features.publicStock ? { show_exact_stock: form.show_exact_stock } : {}),
    ...(features.tax ? { tax_rate_bps: form.tax_percent.trim() ? Math.round(typedNumberOrNaN(form.tax_percent, 2, "en-US") * 100) : null, hsn_code: form.hsn_code.trim() } : {}),
    ...(features.bundles ? { bundle_mode: form.bundle_mode, component_input: form.bundle_mode ? form.parts.filter(part => part.variant_id) : [] } : {}),
    variants: form.variants.map(row => ({ ...(row.id !== undefined ? { id: row.id } : {}), name: row.name.trim() || "Standard",
      options: fromPairs(row.options), sku: row.sku.trim(), price: row.price.trim(), reorder_point: row.reorder_point, sort_order: row.sort_order ?? 0, is_active: row.is_active,
      ...(features.consumableLink ? { linked_product_id: row.linked_product_id ? Number(row.linked_product_id) : null } : {}) })),
  };
}

export function formProblem(form: ProductForm, currency = "usd") {
  if (!form.name.trim()) return t`Give the product a name.`;
  if (!Number.isInteger(form.sort_order) || form.variants.some(row => !Number.isInteger(row.sort_order ?? 0))) return t`Display order must be a whole number.`;
  if (form.variants.some(row => !Number.isInteger(row.reorder_point) || row.reorder_point < 0)) return t`"Reorder at" must be a whole number, 0 or more.`;
  if (!form.variants.length) return t`Add at least one variant.`;
  if (form.variants.some(row => !validShopAmount(row.price, currency))) {
    const example = minorToDecimal(9950, currency);
    return t`Every variant needs a price, like 250 or ${example}.`;
  }
  if (form.bundle_mode && form.parts.some(part => part.variant_id && !(Number.isInteger(part.quantity) && part.quantity >= 1))) return t`Every kit part needs a whole quantity of 1 or more.`;
  if (form.max_per_order.trim() && parseIntegerDraft(form.max_per_order, 1).error) return t`"Most per order" must be a whole number, 1 or more. Leave it empty for no limit.`;
  const tax = readTypedNumber(form.tax_percent, 2, "en-US");
  if (tax.state === "unreadable" || tax.state === "number" && !(tax.value >= 0 && tax.value <= 100)) return t`The tax rate is a percent between 0 and 100.`;
  return "";
}
