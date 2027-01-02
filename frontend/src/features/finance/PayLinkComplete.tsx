import { ph, t } from "@lingui/core/macro";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { CenteredCardLayout } from "../../components/layouts";
import { isRetryable } from "../../lib/api/errors";
import {
  CHECKOUT_ENTRY_MS, PAY_LINK_CHECKOUT_KEY, SHOP_CHECKOUT_KEY, forgetAccountlessCheckouts, readEntry, rememberPayLinkCheckout,
  shopAtCheckout,
} from "../../lib/checkoutReturn";
import { formatMoney } from "../../lib/money";
import { removeSession } from "../../lib/safeStorage";
import { tenantPath, useOptionalTenant } from "../../lib/tenant";
import { giftCheckoutEntry, markGiftCheckoutCancelled } from "../donations/giftCheckout";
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

/** persona-fx-public r4 F1: a page left open stops showing what the entry named once its 30 minutes are over. */
function useEntryExpired(leftAt?: number) {
  const [expired, setExpired] = useState(false);
  useEffect(() => {
    if (leftAt === undefined) return;
    const wait = leftAt + CHECKOUT_ENTRY_MS - Date.now();
    if (wait <= 0) { setExpired(true); return; }
    const timer = window.setTimeout(() => setExpired(true), wait);
    // persona-fx-public r5 F2: a timer can stand still while the laptop sleeps or the page waits for Back; the clock decides.
    const check = () => { if (Date.now() - leftAt >= CHECKOUT_ENTRY_MS) setExpired(true); };
    document.addEventListener("visibilitychange", check);
    window.addEventListener("pageshow", check);
    return () => { window.clearTimeout(timer); document.removeEventListener("visibilitychange", check); window.removeEventListener("pageshow", check); };
  }, [leftAt]);
  useEffect(() => { if (expired) forgetAccountlessCheckouts(); }, [expired]);
  return expired;
}

/**
 * persona-fx-public r2 F4 / r3 F1: every account-less checkout returns here. A receipt is shown only for the
 * charge this return belongs to: the pay link this tab left from AND whose `attempt` matches the one in the return
 * address. Anything else (another checkout's return, an entry older than 30 minutes, another tab) gets neutral
 * words, never an amount or a reference. Decision 2300: a reload in the same tab still shows the receipt; the
 * entry lasts until the next checkout starts, the tab closes, or 30 minutes have passed.
 */
export function PayLinkComplete({ cancelled, attempt }: { cancelled: boolean; attempt: string }) {
  const mode = useOptionalTenant()?.mode ?? "central";
  const [giftEntry] = useState(giftCheckoutEntry); // a gift's checkout comes back here too (screens-07 r2 F5)
  const [shopEntry] = useState(() => giftEntry ? null : shopAtCheckout());
  const [payLink] = useState(() => giftEntry || shopEntry ? null : readEntry(PAY_LINK_CHECKOUT_KEY));
  const expired = useEntryExpired(giftEntry?.at ?? shopEntry?.at ?? payLink?.at);
  const gift = expired ? "" : giftEntry?.token ?? "";
  const shop = expired ? null : shopEntry;
  const token = expired ? "" : payLink?.value ?? "";
  useEffect(() => { if (cancelled) markGiftCheckoutCancelled(); }, [cancelled]);
  const link = useQuery({ queryKey: ["pay-link", token], queryFn: () => payLinkRequest<PayLink>(encodeURIComponent(token)),
    retry: false, enabled: Boolean(token) });
  const data = link.data;
  const ours = Boolean(data && attempt && data.attempt === attempt);
  useEffect(() => { if (shopEntry) removeSession(SHOP_CHECKOUT_KEY); }, [shopEntry]);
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
  if (token && link.isLoading) return <CenteredCardLayout title={t`Checking your payment`} state={{ status: "loading" }}
    body="" primary={{ label: t`Loading`, disabled: true }} />;
  if (token && link.error && isRetryable(link.error)) {
    return <CenteredCardLayout media={{ icon: "CircleAlert", tone: "warn" }} title={t`We couldn't check your payment yet`}
      body={t`Your payment may still have gone through. Try again in a moment.`} state={{ status: "ready" }}
      primary={{ label: t`Try again`, onClick: () => { void link.refetch(); }, pending: link.isFetching }} />;
  }
  if (!ours || !data) {
    return <CenteredCardLayout media={cancelled ? { icon: "CircleAlert", tone: "warn" } : { icon: "CheckCircle", tone: "success" }}
      title={cancelled ? t`Payment cancelled` : t`Thank you`} primary={goHome()} state={{ status: "ready" }}
      body={cancelled ? t`Nothing was charged. Use the link in your email to pay online again, or pay the space another way.`
        // persona-fx-public r5 F1: no mail reaches a pay-link payer, but the link itself shows "Paid" until it expires.
        : t`If your payment went through, the space has it on record. To check, open the link you paid from again, or see the e-mail about your gift or order.`} />;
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
