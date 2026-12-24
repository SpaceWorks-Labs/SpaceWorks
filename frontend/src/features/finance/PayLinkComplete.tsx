import { ph, t } from "@lingui/core/macro";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { CenteredCardLayout } from "../../components/layouts";
import { isRetryable } from "../../lib/api/errors";
import {
  PAY_LINK_CHECKOUT_KEY, SHOP_CHECKOUT_KEY, payLinkAtCheckout, rememberPayLinkCheckout, shopAtCheckout,
} from "../../lib/checkoutReturn";
import { formatMoney } from "../../lib/money";
import { removeSession } from "../../lib/safeStorage";
import { tenantPath, useOptionalTenant } from "../../lib/tenant";
import { giftAtCheckout, markGiftCheckoutCancelled } from "../donations/giftCheckout";
import { payLinkRequest } from "./financeApi";
import type { PayLink } from "./PayLinkPage";

/** The link this tab left for checkout (same tab only; never part of the provider's return address). */
export const rememberCheckoutToken = rememberPayLinkCheckout;

export const settledPayment = (status?: string) => status === "paid_online" || status === "paid_offline";

/** What was paid, its reference and the way back to the space (decision 2221: nothing about the payer). */
export function payLinkHome(data: PayLink, mode: "central" | "single") {
  return data.makerspace_slug ? { label: t`Go to ${ph({ makerspace: data.makerspace })}`, href: tenantPath(mode, data.makerspace_slug) } : { label: t`Done`, href: "/" };
}

const goHome = () => ({ label: t`Go home`, href: "/" });

/**
 * persona-fx-public r2 F4 / r3 F1: every account-less checkout returns here. A receipt is shown only for the
 * charge this return belongs to: the pay link this tab left from AND whose `attempt` matches the one in the return
 * address. Anything else (another checkout's return, an entry from an earlier visitor, a reload after the result
 * was shown) gets neutral words, never an amount or a reference. The entry is forgotten once the result is shown.
 */
export function PayLinkComplete({ cancelled, attempt }: { cancelled: boolean; attempt: string }) {
  const mode = useOptionalTenant()?.mode ?? "central";
  const [gift] = useState(giftAtCheckout); // a gift's checkout comes back here too (screens-07 r2 F5)
  const [shop] = useState(shopAtCheckout);
  const [token] = useState(() => gift || shop ? "" : payLinkAtCheckout());
  useEffect(() => { if (cancelled) markGiftCheckoutCancelled(); }, [cancelled]);
  const link = useQuery({ queryKey: ["pay-link", token], queryFn: () => payLinkRequest<PayLink>(encodeURIComponent(token)),
    retry: false, enabled: Boolean(token) });
  const data = link.data;
  const ours = Boolean(data && attempt && data.attempt === attempt);
  const final = ours && (cancelled || data?.status !== "pending");
  useEffect(() => { if (final) removeSession(PAY_LINK_CHECKOUT_KEY); }, [final]);
  useEffect(() => { if (shop) removeSession(SHOP_CHECKOUT_KEY); }, [shop]);
  if (gift) {
    const backToGift = { label: t`Back to your gift`, href: `/donate/gift/${encodeURIComponent(gift)}` };
    return <CenteredCardLayout media={cancelled ? { icon: "CircleAlert", tone: "warn" } : { icon: "CheckCircle", tone: "success" }}
      title={cancelled ? t`Payment cancelled` : t`Thank you`} primary={backToGift} state={{ status: "ready" }}
      body={cancelled ? t`Nothing was charged. You can go back to your gift and try again, or pay the space another way.`
        : t`Your payment is being confirmed by the provider. Your gift page shows when it has arrived.`} />;
  }
  if (shop) {
    const back = shop.token ? { label: t`Back to your order`, href: tenantPath(mode, shop.slug, `shop/order/${encodeURIComponent(shop.token)}`) }
      : { label: t`Back to the shop`, href: tenantPath(mode, shop.slug, "shop") };
    return <CenteredCardLayout media={cancelled ? { icon: "CircleAlert", tone: "warn" } : { icon: "CheckCircle", tone: "success" }}
      title={cancelled ? t`Payment cancelled` : t`Thank you`} primary={back} state={{ status: "ready" }}
      body={cancelled ? t`Nothing was charged. Your order is kept for a short while; you can pay it from your order link.`
        : t`Your order is paid once the provider confirms it. The confirmation e-mail has your order link.`} />;
  }
  if (token && link.isLoading) return <CenteredCardLayout title={t`Checking your payment`} state={{ status: "loading" }} />;
  if (token && link.error && isRetryable(link.error)) {
    return <CenteredCardLayout media={{ icon: "CircleAlert", tone: "warn" }} title={t`We couldn't check your payment yet`}
      body={t`Your payment may still have gone through. Try again in a moment.`} state={{ status: "ready" }}
      primary={{ label: t`Try again`, onClick: () => { void link.refetch(); }, pending: link.isFetching }} />;
  }
  if (!ours || !data) {
    return <CenteredCardLayout media={cancelled ? { icon: "CircleAlert", tone: "warn" } : { icon: "CheckCircle", tone: "success" }}
      title={cancelled ? t`Payment cancelled` : t`Thank you`} primary={goHome()} state={{ status: "ready" }}
      body={cancelled ? t`Nothing was charged. Use the link in your email to pay online again, or pay the space another way.`
        : t`If your payment went through, the space has it on record. You can close this page.`} />;
  }
  if (cancelled) {
    return <CenteredCardLayout media={{ icon: "CircleAlert", tone: "warn" }} title={t`Payment cancelled`} state={{ status: "ready" }}
      body={t`Nothing was charged. You can go back to the payment and try again, or pay the space another way.`}
      primary={{ label: t`Back to the payment`, href: `/pay/${encodeURIComponent(token)}` }} />;
  }
  const amount = formatMoney(data.amount, data.currency);
  if (settledPayment(data.status)) {
    return <CenteredCardLayout media={{ icon: "CheckCircle", tone: "success" }} eyebrow={data.makerspace} title={t`Paid ${ph({ amount })}`}
      body={<div className="grid gap-1"><p>{t`Paid ${ph({ amount })} for ${ph({ label: data.label })}. Nothing more to pay.`}</p>
        {data.reference ? <p className="text-sm text-muted">{t`Reference ${ph({ reference: data.reference })}`}</p> : null}</div>}
      primary={payLinkHome(data, mode)} state={{ status: "ready" }} />;
  }
  if (data.status !== "pending") {
    // Waived or cancelled while the payer was at the provider: money may still have been taken.
    return <CenteredCardLayout media={{ icon: "CircleAlert", tone: "warn" }} eyebrow={data.makerspace} title={t`Payment`}
      body={t`This charge no longer needs paying. If you were charged, contact the space.`}
      primary={payLinkHome(data, mode)} state={{ status: "ready" }} />;
  }
  return <CenteredCardLayout media={{ icon: "CheckCircle", tone: "success" }} eyebrow={data.makerspace} title={t`Thank you`}
    body={t`Your payment is being confirmed by the provider. You can close this page.`} state={{ status: "ready" }}
    content={<button type="button" className="desk-button" disabled={link.isFetching} onClick={() => { void link.refetch(); }}>{t`Refresh`}</button>}
    primary={payLinkHome(data, mode)} />;
}
