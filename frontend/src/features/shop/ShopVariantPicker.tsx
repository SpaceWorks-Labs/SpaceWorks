import { ph, t } from "@lingui/core/macro";
import { SHOP_MAX_VARIANT_QUANTITY } from "./useShopCart";
import { Field, StatusPill } from "../../components/ui";
import { parseIntegerDraft } from "../../lib/integerDraft";
import { boxText, readTypedNumber } from "../../lib/typedNumber";
import { shopMoney, stockLabel, type ShopPublicProduct } from "./shopApi";

const optionText = (options: Record<string, string>) => Object.entries(options).map(([key, value]) => `${key}: ${value}`).join(", ");

/** The quantity typed in the picker, or null while the box is empty, unreadable or below 1 (decision 2326). */
export function typedShopQuantity(text: string) {
  const read = readTypedNumber(text);
  return read.state === "number" && read.value >= 1 ? read.value : null;
}

/** One radio per variant, sold-out ones disabled; quantity is capped by the per-order limit when there is one. */
export function ShopVariantPicker({ product, currency, variantId, quantity, onVariant, onQuantity }: {
  product: ShopPublicProduct; currency: string; variantId: number | null; quantity: string;
  onVariant: (id: number) => void; onQuantity: (quantity: string) => void;
}) {
  const many = product.variants.length > 1;
  const max = Math.min(product.max_per_order ?? SHOP_MAX_VARIANT_QUANTITY, SHOP_MAX_VARIANT_QUANTITY);
  // line-web-04b-r5: the box keeps its text; an emptied or unreadable quantity is named here and never becomes 1.
  // Only a typed number above the per-order limit is brought down to it.
  const problem = parseIntegerDraft(quantity, 1, max).error ?? undefined;
  const type = (text: string) => {
    const read = readTypedNumber(text, 0, "en-US");
    onQuantity(read.state === "number" && read.value > max ? String(max) : text);
  };
  return <div className="grid gap-4">
    {many ? <fieldset className="grid gap-2">
      <legend className="mb-1 text-sm font-semibold text-ink">{t`Choose an option`}</legend>
      {product.variants.map(variant => {
        const stock = stockLabel(variant);
        const detail = optionText(variant.options ?? {});
        return <label key={variant.id} className={`flex min-h-11 flex-wrap items-center gap-3 rounded-xl border p-3 ${variantId === variant.id ? "border-ink" : "border-line"} ${variant.sold_out ? "bg-surface text-muted" : "cursor-pointer"}`}>
          <input type="radio" name={`variant-${product.id}`} value={variant.id} checked={variantId === variant.id} disabled={variant.sold_out}
            onChange={() => onVariant(variant.id)} />
          <span className="grid min-w-0 flex-1 gap-0.5">
            <span className={`font-semibold ${variant.sold_out ? "text-muted" : "text-ink"}`}>{variant.name || product.name}</span>
            {detail && detail !== variant.name ? <span className="text-sm text-muted">{detail}</span> : null}
          </span>
          {variant.price !== null ? <span className="tabular-nums">{shopMoney(variant.price, currency)}</span> : null}
          {stock ? <StatusPill label={stock.label} tone={stock.tone} /> : null}
        </label>;
      })}
    </fieldset> : null}
    <Field label={t`Quantity`} error={problem}><input className="desk-input min-h-11 w-28 font-normal tabular-nums" type="number" min={1} max={max}
        value={quantity.replace("\u0000", "")} onChange={event => type(boxText(event.target))} /></Field>
    {product.max_per_order ? <p className="text-sm text-muted">{t`At most ${ph({ maxPerOrder: product.max_per_order })} per order.`}</p> : null}
  </div>;
}
