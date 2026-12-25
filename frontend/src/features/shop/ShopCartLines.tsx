import { ph, t } from "@lingui/core/macro";
import { Minus, Plus, Trash2 } from "lucide-react";
import { useState } from "react";

import { shopMoney, type ShopQuote } from "./shopApi";
import { SHOP_MAX_VARIANT_QUANTITY, type CartLine } from "./useShopCart";

/** Basket rows with quantity steppers. 44px targets; every control names the line it changes. */
export function ShopCartLines({ lines, currency, prices, onQuantity, onRemove, disabled = false }: {
  lines: CartLine[]; currency: string; prices?: ShopQuote["lines"]; onQuantity: (variantId: number, quantity: number) => void;
  onRemove: (variantId: number) => void; disabled?: boolean;
}) {
  if (!lines.length) return <p className="text-sm text-muted">{t`Your basket is empty.`}</p>;
  return <ul className="grid gap-3" aria-label={t`Basket`}>
    {lines.map(line => {
      const price = prices?.find(row => row.variant_id === line.variantId)?.unit_amount;
      const max = Math.min(line.max || SHOP_MAX_VARIANT_QUANTITY, SHOP_MAX_VARIANT_QUANTITY);
      return <li key={line.variantId} className="flex min-w-0 flex-wrap items-center gap-3 rounded-xl border border-line p-3">
        <span className="grid min-w-0 flex-1 basis-40 gap-0.5">
          <span className="break-words font-semibold text-ink">{line.label}</span>
          {price !== undefined ? <span className="text-sm tabular-nums text-muted">{t`${ph({ shopMoney: shopMoney(price, currency) })} each`}</span> : null}
        </span>
        <span className="flex items-center gap-1">
          <button type="button" className="desk-button min-h-11 min-w-11 px-0" aria-label={t`One fewer ${ph({ label: line.label })}`} disabled={disabled}
            onClick={() => onQuantity(line.variantId, line.quantity - 1)}><Minus aria-hidden="true" size={18} /></button>
          <QuantityBox quantity={line.quantity} max={max} label={t`${ph({ quantity: line.quantity })} of ${ph({ label: line.label })}`}
            disabled={disabled} onQuantity={next => onQuantity(line.variantId, next)} />
          <button type="button" className="desk-button min-h-11 min-w-11 px-0" aria-label={t`One more ${ph({ label: line.label })}`}
            disabled={disabled || line.quantity >= max} title={line.quantity >= max ? t`At most ${max} per order` : undefined}
            onClick={() => onQuantity(line.variantId, line.quantity + 1)}><Plus aria-hidden="true" size={18} /></button>
          <button type="button" className="desk-button-danger-outline min-h-11 min-w-11 px-0" aria-label={t`Remove ${ph({ label: line.label })}`} disabled={disabled}
            onClick={() => onRemove(line.variantId)}><Trash2 aria-hidden="true" size={18} /></button>
        </span>
      </li>;
    })}
  </ul>;
}

/** A quantity can be typed, so forty of one item is not forty presses. An empty or partial entry
 * changes nothing and is put back on leaving the box; removing a line stays on its own button. */
function QuantityBox({ quantity, max, label, disabled, onQuantity }: {
  quantity: number; max: number; label: string; disabled: boolean; onQuantity: (quantity: number) => void;
}) {
  const [typed, setTyped] = useState<string | null>(null);
  return <input className="desk-input min-h-11 w-16 text-center font-semibold tabular-nums" inputMode="numeric" aria-label={label}
    value={typed ?? String(quantity)} disabled={disabled} onBlur={() => setTyped(null)}
    onChange={event => {
      const text = event.target.value.replace(/\D/g, "").slice(0, 3);
      setTyped(text);
      if (Number(text) >= 1) onQuantity(Math.min(Number(text), max));
    }} />;
}
