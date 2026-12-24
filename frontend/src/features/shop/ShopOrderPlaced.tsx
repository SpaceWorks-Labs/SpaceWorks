import { formatLocale } from "../../lib/format";
import { ph, t } from "@lingui/core/macro";
import { Receipt } from "lucide-react";

import { RouteLink } from "../../components/ui/RouteLink";
import { shopMoney, type ShopBuyerOrder } from "./shopApi";

export type Placed = { order: ShopBuyerOrder; status_token: string; signedIn: boolean; paymentNotOpened?: boolean };

/** No online payment: the order is held and paid at the desk; the pickup code is what staff ask for. */
export function ShopOrderPlaced({ placed, path }: { placed: Placed; path: (part?: string) => string }) {
  const { order } = placed;
  const href = placed.signedIn ? path(`member/shop-orders/${order.id}`)
    : placed.status_token ? path(`shop/order/${encodeURIComponent(placed.status_token)}`) : "";
  const due = Number(order.amount_due) > 0;
  const held = order.expires_at ? new Date(order.expires_at).toLocaleString(formatLocale(), { dateStyle: "medium", timeStyle: "short" }) : "";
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
  return <div role="status" className="grid gap-3">
    <p className="flex items-center gap-2 title-section"><Receipt aria-hidden="true" size={20} />{t`Order placed`}</p>
    <p>{placed.paymentNotOpened && due ? notOpened : due ? t`Pay ${ph({ shopMoney: shopMoney(order.amount_due, order.currency) })} at the desk when you collect.` : t`Nothing to pay. Collect it at the desk.`}</p>
    <div className="rounded-xl border border-line bg-surface p-4">
      <p className="text-sm text-muted">{t`Your pickup code`}</p>
      <p className="code-text text-3xl font-semibold tracking-widest text-ink">{order.pickup_code}</p>
      {held ? <p className="mt-1 text-sm text-muted">{t`Held until ${ph({ expiresAt: held })}.`}</p> : null}
    </div>
    <p className="text-sm text-muted">{placed.signedIn ? t`Your orders are listed in your member area.` : t`We emailed you this code and a link to follow your order.`}</p>
    <div className="flex flex-wrap gap-2">
      {placed.signedIn && placed.paymentNotOpened && due ? <RouteLink href={path("member/payments")} className="desk-button-brand min-h-11">{t`Pay from your payments page`}</RouteLink> : null}
      {href ? <RouteLink href={href} className="desk-button min-h-11">{t`Follow this order`}</RouteLink> : null}
    </div>
  </div>;
}
