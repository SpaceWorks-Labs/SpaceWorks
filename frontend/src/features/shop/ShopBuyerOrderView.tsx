import { formatZonedDateTime } from "../../lib/format";
import { ph, t } from "@lingui/core/macro";
import { StatusPill } from "../../components/ui";
import { isUnpaid, orderStatus, shopMoney, type ShopBuyerOrder } from "./shopApi";
import { ShopOrderHistory } from "./ShopOrderHistory";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { ScrollRegion } from "../../components/ui/ScrollRegion";

// An order's times read on the space's clock, named when it is not the reader's (line-web-04a-r3 F4, r4 F2).
const zoneOf = (order: ShopBuyerOrder) => (order as ShopBuyerOrder & { space_timezone?: string }).space_timezone;
const when = (value: string | null, order: ShopBuyerOrder) => value ? formatZonedDateTime(value, zoneOf(order)) : "";
const heldUntil = (order: ShopBuyerOrder) => when(order.expires_at ?? null, order);

function pickupSentence(order: ShopBuyerOrder) {
  const place = order.pickup_at === "event" && order.pickup_event_title ? order.pickup_event_title : order.space_name;
  const held = order.expires_at && ["held", "awaiting_payment"].includes(order.status) ? heldUntil(order) : "";
  if (place && held) return t`Pick up at ${place}. Held until ${held}.`;
  if (place) return t`Pick up at ${place}.`;
  return held ? t`Pick up at the space. Held until ${held}.` : t`Pick up at the space.`;
}

/** A buyer's view of one order: what to show at the desk, what was bought and what is still owed. */
/** `payOnline`: the guest page offers Pay online (DEFECTS-UXA B1), so the balance is not only payable at the desk. */
export function ShopBuyerOrderView({ order, staff = false, payOnline = false }: { order: ShopBuyerOrder; staff?: boolean; payOnline?: boolean }) {
  const status = orderStatus(order.status, order.payment_waived);
  const taxInclusive = order.tax_inclusive ?? Number(order.amount_due) === Number(order.total);
  const money = (value: string) => shopMoney(value, order.currency);
  const live = !["collected", "cancelled", "unfulfilled", "refunded"].includes(order.status);
  const interrupted = live && order.pickup_requires_staff_confirmation;
  return <div className="grid gap-5">
    <div className="flex flex-wrap items-center gap-3"><StatusPill label={status.label} tone={status.tone} />
      <span className="text-sm text-muted">{t`Order #${ph({ orderId: order.id })} · ${ph({ when: when(order.created_at, order) })}`}</span></div>
    {interrupted ? <LiveStatus as="div" className="rounded-xl border border-line bg-surface p-4">
      <p>{staff ? t`Confirm an in-person pickup arrangement before handing over this order.`
        : t`Your event pickup is unavailable. Contact the makerspace to confirm where to collect this order.`}</p>
      {order.expires_at && ["held", "awaiting_payment"].includes(order.status)
        ? <p className="mt-1 text-sm text-muted">{t`Held until ${ph({ when: heldUntil(order) })}.`}</p> : null}
    </LiveStatus> : null}
    {live && !interrupted && order.pickup_code ? <div className="rounded-xl border border-line bg-surface p-4">
      <p className="text-sm text-muted">{t`Show this code at the desk`}</p>
      <p className="code-text text-3xl font-semibold tracking-widest text-ink">{order.pickup_code}</p>
      <p className="mt-1 text-sm text-muted">{pickupSentence(order)}</p>
    </div> : null}
    <ScrollRegion label={t`Items in this order`}><table className="w-full text-sm">
      <caption className="sr-only">{t`Items in this order`}</caption>
      <thead><tr className="border-b border-line text-left text-muted">
        <th scope="col" className="py-2 font-semibold">{t`Item`}</th><th scope="col" className="py-2 text-right font-semibold">{t`Qty`}</th>
        <th scope="col" className="py-2 text-right font-semibold">{t`Amount`}</th></tr></thead>
      <tbody>{order.lines.map(line => <tr key={line.id} className="border-b border-line align-top">
        <td className="py-2 pr-3">{line.label}{Number(line.discount_amount) > 0 ? <span className="block text-muted">{t`Discount −${ph({ discountAmount: money(line.discount_amount) })}`}</span> : null}</td>
        <td className="py-2 text-right tabular-nums">{line.quantity}</td>
        <td className="py-2 text-right tabular-nums">{money(line.line_total)}</td></tr>)}</tbody>
    </table></ScrollRegion>
    <dl className="grid gap-1 text-sm">
      {/* Tax added on top needs the net it was added to, so the rows read Subtotal, Tax, Total (line-web-04a-r3 F5). */}
      {!taxInclusive && Number(order.tax_total) > 0 ? <div className="flex justify-between"><dt className="text-muted">{t`Subtotal`}</dt><dd className="tabular-nums">{money(order.subtotal)}</dd></div> : null}
      {Number(order.discount_total) > 0 ? <div className="flex justify-between"><dt className="text-muted">{t`Discount`}</dt><dd className="tabular-nums">−{money(order.discount_total)}</dd></div> : null}
      {Number(order.tax_total) > 0 ? <div className="flex justify-between"><dt className="text-muted">{taxInclusive ? t`Tax included` : t`Tax`}</dt><dd className="tabular-nums">{money(order.tax_total)}</dd></div> : null}
      <div className="flex justify-between text-base font-semibold text-ink"><dt>{order.paid_at && !(order as ShopBuyerOrder & { payment_waived?: boolean }).payment_waived ? t`Total charged` : t`Order total`}</dt><dd className="tabular-nums">{money(order.amount_due)}</dd></div>
      {isUnpaid(order.status) && Number(order.amount_due) > 0 ? <div className="flex justify-between font-semibold text-ink"><dt>{interrupted ? t`Amount due` : payOnline ? t`Still to pay` : order.status === "held" ? t`Amount due` : t`To pay at the desk`}</dt><dd className="tabular-nums">{money(order.amount_due)}</dd></div> : null}
    </dl>
    <ShopOrderHistory order={order} />
  </div>;
}
