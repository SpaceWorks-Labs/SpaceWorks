import { formatZonedDateTime } from "../../lib/format";
import { ph, t } from "@lingui/core/macro";
import { Receipt } from "lucide-react";

import { RouteLink } from "../../components/ui/RouteLink";
import { isUnpaid, shopMoney, type ShopBuyerOrder } from "./shopApi";
import { LiveStatus } from "../../components/ui/LiveStatus";

export type Placed = { order: ShopBuyerOrder; status_token: string; signedIn: boolean; paymentNotOpened?: boolean };

const PAID_STATES = new Set(["paid", "ready", "collected"]);

/**
 * A retry's Idempotency-Key returns the earlier order in whatever state it is now (backend-B23 r3 F1). A cancelled,
 * lapsed, refunded or out-of-stock one holds nothing, so the checkout keeps the basket and shows this instead of
 * "Order placed" (line-web-04a-r3 F2). Empty for an order that is still open or paid.
 */
export function earlierOrderNotice(order: Pick<ShopBuyerOrder, "status" | "paid_at">): string {
  if (isUnpaid(order.status) || PAID_STATES.has(order.status)) return "";
  return order.paid_at ? t`Your earlier order was closed. Place it again to order now.`
    : t`Your earlier order was cancelled or ran out of time, and nothing was charged. Place it again to order now.`;
}

/** No online payment: the order is held and paid at the desk; the pickup code is what staff ask for. */
export function ShopOrderPlaced({ placed, path }: { placed: Placed; path: (part?: string) => string }) {
  const { order } = placed;
  const href = placed.signedIn ? path(`member/shop-orders/${order.id}`)
    : placed.status_token ? path(`shop/order/${encodeURIComponent(placed.status_token)}`) : "";
  // Paid, ready or collected with money due: an earlier order the retry found, shown in its real state, never asked
  // to pay again. A priced order is never paid in its first answer, but a free one is settled at once, so a new free
  // order stays "Order placed" (line-web-04a-r4 F1).
  const settled = PAID_STATES.has(order.status);
  const paid = settled && Number(order.amount_due) > 0;
  const due = !settled && Number(order.amount_due) > 0;
  // The hold ends at the desk: the space's clock, named when it is not the reader's (line-web-04a-r3 F4).
  const held = order.expires_at ? formatZonedDateTime(order.expires_at, (order as ShopBuyerOrder & { space_timezone?: string }).space_timezone) : "";
  // A guest pays online from the order status page (Pay online); a member from their payments page, where a pending shop
  // charge offers a payment link while the rail is on (line-web-04a-r3 F1). A guest with no status link pays at the desk.
  const guestOnline = !placed.signedIn && Boolean(placed.status_token);
  const notOpened = placed.signedIn ? (held
    ? t`We couldn't open the payment page. Your order is held until ${ph({ held })}. Pay online from your payments page or at the desk before then.`
    : t`We couldn't open the payment page. Pay online from your payments page or at the desk.`)
    : !held ? (guestOnline ? t`We couldn't open the payment page. Pay online from your order page or at the desk.`
      : t`We couldn't open the payment page. Pay at the desk when you collect.`)
      : guestOnline ? t`We couldn't open the payment page. Your order is held until ${ph({ held })}. Pay online from your order page or at the desk before then.`
        : t`We couldn't open the payment page. Your order is held until ${ph({ held })}. Pay at the desk before then.`;
  // The result, the payment line and the pickup code speak once through the page announcer (aud-a11y-r3 F1).
  return <div className="grid gap-3"><LiveStatus as="div" className="grid gap-3">
    <p className="flex items-center gap-2 title-section"><Receipt aria-hidden="true" size={20} />{paid ? t`Your earlier order` : t`Order placed`}</p>
    <p>{paid ? (order.status === "collected" ? t`This order is already paid and collected.` : t`This order is already paid. Collect it at the desk with this code.`)
      : settled && order.status === "collected" ? t`Nothing to pay. This order has been collected.`
      : placed.paymentNotOpened && due ? notOpened : due ? t`Pay ${ph({ shopMoney: shopMoney(order.amount_due, order.currency) })} at the desk when you collect.` : t`Nothing to pay. Collect it at the desk.`}</p>
    <div className="rounded-xl border border-line bg-surface p-4">
      <p className="text-sm text-muted">{t`Your pickup code`}</p>
      <p className="code-text text-3xl font-semibold tracking-widest text-ink">{order.pickup_code}</p>
      {held && !settled ? <p className="mt-1 text-sm text-muted">{t`Held until ${ph({ expiresAt: held })}.`}</p> : null}
    </div></LiveStatus>
    <p className="text-sm text-muted">{placed.signedIn ? t`Your orders are listed in your member area.` : t`We emailed you this code and a link to follow your order.`}</p>
    <div className="flex flex-wrap gap-2">
      {placed.signedIn && placed.paymentNotOpened && due ? <RouteLink href={path("member/payments")} className="desk-button-brand min-h-11">{t`Pay from your payments page`}</RouteLink> : null}
      {href ? <RouteLink href={href} className="desk-button min-h-11">{t`Follow this order`}</RouteLink> : null}
    </div>
  </div>;
}
