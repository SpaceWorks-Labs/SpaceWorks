import { t, ph } from "@lingui/core/macro";
import { NumberTextInput, numberTextProblem } from "../../../components/ui/NumberTextInput";
import { useId } from "react";
import { Minus, Plus, Ticket } from "lucide-react";
import { money, type ShopAddon, type ShopTicket } from "./ticketingApi";

export type Basket = {
  tickets: Record<number, number>;
  amounts: Record<number, string>;
  addons: Record<number, { quantity: number; variantId: number | null }>;
};

export const emptyBasket = (): Basket => ({ tickets: {}, amounts: {}, addons: {} });

/** `min` is the smallest order the server takes: the steps go from 0 straight to it, and back (screens-05 F10). */
function Stepper({ label, value, max, min = 1, onChange }: { label: string; value: number; max: number; min?: number; onChange: (next: number) => void }) {
  const more = Math.max(value + 1, min);
  return <div className="flex items-center gap-2" role="group" aria-label={label}>
    <button type="button" className="desk-button px-2" aria-label={t`Fewer ${label}`} disabled={value <= 0}
      onClick={() => onChange(value <= min ? 0 : value - 1)}><Minus aria-hidden="true" size={16} /></button>
    <output className="w-8 text-center font-semibold tabular-nums" aria-live="polite">{value}</output>
    <button type="button" className="desk-button px-2" aria-label={t`More ${label}`} disabled={more > max}
      onClick={() => onChange(more)}><Plus aria-hidden="true" size={16} /></button>
  </div>;
}

function ticketMax(ticket: ShopTicket, orderMax: number) {
  const limits = [orderMax, ticket.per_order_limit || orderMax];
  if (ticket.spots_left != null) limits.push(Math.floor(ticket.spots_left / Math.max(ticket.seats_per_ticket, 1)));
  if (ticket.audience === "member") limits.push(1);
  return Math.max(Math.min(...limits), 0);
}

/** Ticket types and add-ons with quantity steppers. Prices are the server's; nothing is priced here.
 * `free` (#184: event charges off in this space) shows no price at all; everything is free. */
export function TicketShopPicker({ tickets, addons, currency, orderMax, basket, onChange, free = false, checkOptions = false }: {
  tickets: ShopTicket[]; addons: ShopAddon[]; currency: string; orderMax: number;
  basket: Basket; onChange: (next: Basket) => void; free?: boolean;
  /** After a try to review: mark each chosen add-on that still needs its size or option. */
  checkOptions?: boolean;
}) {
  const setTicket = (id: number, quantity: number) => onChange({ ...basket, tickets: { ...basket.tickets, [id]: quantity } });
  const setAddon = (id: number, patch: Partial<{ quantity: number; variantId: number | null }>) => onChange({
    ...basket, addons: { ...basket.addons, [id]: { ...(basket.addons[id] ?? { quantity: 0, variantId: null }), ...patch } } });
  const errorPrefix = useId();
  return <div className="grid gap-4">
    <ul className="grid gap-3" aria-label={t`Tickets`}>
      {tickets.map(ticket => <li key={ticket.id} className="grid gap-2 rounded-card border border-line p-3">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="grid gap-0.5">
            <span className="flex items-center gap-2 font-semibold text-ink"><Ticket aria-hidden="true" size={18} />{ticket.name}</span>
            <span className="text-sm text-muted">
              {free ? t`Free` : ticket.pricing_mode === "pwyw" ? t`Pay what you want, from ${ph({ money: money(ticket.min_amount, currency) })}` : money(ticket.amount, currency)}
              {ticket.seats_per_ticket > 1 ? <>{" · "}{t`admits ${ph({ seats: ticket.seats_per_ticket })}`}</> : null}
              {ticket.min_quantity > 1 ? <>{" · "}{t`at least ${ph({ minimum: ticket.min_quantity })}`}</> : null}
              {ticket.spots_left != null && !ticket.sold_out ? <>{" · "}{t`${ph({ left: ticket.spots_left })} left`}</> : null}
            </span>
            {ticket.next_tier && !free ? <span className="text-xs text-muted">{t`Next: ${ph({ name: ticket.next_tier.name })} at ${ph({ money: money(ticket.next_tier.amount, currency) })}`}</span> : null}
          </div>
          {ticket.sold_out ? <span className="text-sm font-semibold text-muted">{t`Sold out`}</span>
            : <Stepper label={ticket.name} value={basket.tickets[ticket.id] ?? 0} max={ticketMax(ticket, orderMax)} min={ticket.min_quantity}
              onChange={next => setTicket(ticket.id, next)} />}
        </div>
        {!free && ticket.pricing_mode === "pwyw" && (basket.tickets[ticket.id] ?? 0) > 0 ? <label className="grid gap-1 text-sm font-semibold">
          {t`Amount per ticket (${ph({ currency: currency.toUpperCase() })})`}<NumberTextInput money required currency={currency} className="desk-input" value={basket.amounts[ticket.id] ?? ticket.amount}
            onChange={text => onChange({ ...basket, amounts: { ...basket.amounts, [ticket.id]: text } })} />
        </label> : null}
      </li>)}
    </ul>
    {addons.length ? <fieldset className="grid gap-3">
      <legend className="eyebrow">{t`Add-ons`}</legend>
      {addons.map(addon => {
        const current = basket.addons[addon.id] ?? { quantity: 0, variantId: null };
        const errorId = `${errorPrefix}-${addon.id}`, missing = checkOptions && needsOption(addon, current);
        return <div key={addon.id} className="flex flex-wrap items-center justify-between gap-3 rounded-card border border-line p-3">
          <span className="grid gap-0.5"><span className="font-semibold text-ink">{addon.name}</span>
            <span className="text-sm text-muted">{free ? t`Free` : money(addon.amount, currency)}{addon.description ? ` · ${addon.description}` : ""}</span></span>
          {addon.sold_out ? <span className="text-sm font-semibold text-muted">{t`Sold out`}</span> : <div className="flex min-w-0 max-w-full flex-wrap items-center gap-2">
            {addon.variants.length ? <label className="flex min-w-0 max-w-full items-center gap-2 text-sm">{t`Option`}<select className="desk-input min-w-0 max-w-full" value={current.variantId ?? ""}
                aria-invalid={missing || undefined} aria-describedby={missing ? errorId : undefined} onChange={event => setAddon(addon.id, { variantId: event.target.value ? Number(event.target.value) : null })}>
                <option value="">{t`Choose`}</option>
                {addon.variants.map(variant => <option key={variant.id} value={variant.id} disabled={variant.sold_out}>{variant.label}{variant.sold_out ? ` ${t`(sold out)`}` : ""}</option>)}
              </select></label> : null}
            <Stepper label={addon.name} value={current.quantity} max={addon.per_order_limit || 10} onChange={next => setAddon(addon.id, { quantity: next })} />
          </div>}
          {missing ? <p id={errorId} role="alert" className="basis-full text-sm text-danger">{t`Choose an option for ${ph({ name: addon.name })}.`}</p> : null}
        </div>;
      })}
    </fieldset> : null}
  </div>;
}

/** A chosen pay-what-you-want ticket whose amount is empty or not one clear amount is never sent (line-web-04b r6). */
export const basketAmountUnclear = (basket: Basket, tickets: ShopTicket[], currency: string) => tickets.some(ticket => {
  const typed = basket.amounts[ticket.id];
  return ticket.pricing_mode === "pwyw" && (basket.tickets[ticket.id] ?? 0) > 0 && typed !== undefined && typed !== ticket.amount
    && (!typed.trim() || numberTextProblem(typed, { money: true, currency }) !== null);
});

const needsOption = (addon: ShopAddon, item?: { quantity: number; variantId: number | null }) =>
  Boolean(addon.variants.length && item && item.quantity > 0 && item.variantId === null);
/** The server refuses an add-on with sizes or options until one is chosen; the shops check before asking for a price. */
export const basketNeedsOption = (basket: Basket, addons: ShopAddon[]) => addons.some(addon => needsOption(addon, basket.addons[addon.id]));

export function basketRequest(basket: Basket, tickets: ShopTicket[]) {
  return {
    tickets: tickets.filter(ticket => (basket.tickets[ticket.id] ?? 0) > 0).map(ticket => ({
      ticket_type_id: ticket.id, quantity: basket.tickets[ticket.id],
      ...(ticket.pricing_mode === "pwyw" ? { amount: basket.amounts[ticket.id] ?? ticket.amount } : {}),
    })),
    addons: Object.entries(basket.addons).filter(([, item]) => item.quantity > 0).map(([id, item]) => ({
      addon_id: Number(id), variant_id: item.variantId, quantity: item.quantity })),
  };
}
