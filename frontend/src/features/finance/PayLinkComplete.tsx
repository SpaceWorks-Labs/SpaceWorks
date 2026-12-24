import { ph, t } from "@lingui/core/macro";
import { useQuery } from "@tanstack/react-query";

import { CenteredCardLayout } from "../../components/layouts";
import { formatMoney } from "../../lib/money";
import { tenantPath, useOptionalTenant } from "../../lib/tenant";
import { payLinkRequest } from "./financeApi";
import type { PayLink } from "./PayLinkPage";

/** The link this tab left for checkout. sessionStorage, same tab only; never part of the provider's return address. */
export const PAY_LINK_TOKEN_KEY = "spaceworks.payLink.checkout";
export const rememberCheckoutToken = (token: string) => { try { window.sessionStorage.setItem(PAY_LINK_TOKEN_KEY, token); } catch { /* storage off */ } };
const checkoutToken = () => { try { return window.sessionStorage.getItem(PAY_LINK_TOKEN_KEY) ?? ""; } catch { return ""; } };

export const settledPayment = (status?: string) => status === "paid_online" || status === "paid_offline";

/** What was paid, its reference and the way back to the space (decision 2221: nothing about the payer). */
export function payLinkHome(data: PayLink, mode: "central" | "single") {
  return data.makerspace_slug ? { label: t`Go to ${ph({ makerspace: data.makerspace })}`, href: tenantPath(mode, data.makerspace_slug) } : { label: t`Done`, href: "/" };
}

/**
 * persona-fx-public r2 F4: the provider sends both outcomes back to /pay/complete. With the link this tab left
 * from, show the settled charge (or "being confirmed" with Refresh while the webhook is on its way); after a
 * cancelled checkout offer the way back to the payment. Without one, the old generic page stays.
 */
export function PayLinkComplete({ cancelled }: { cancelled: boolean }) {
  const mode = useOptionalTenant()?.mode ?? "central";
  const token = checkoutToken();
  const link = useQuery({ queryKey: ["pay-link", token], queryFn: () => payLinkRequest<PayLink>(encodeURIComponent(token)),
    retry: false, enabled: Boolean(token) && !cancelled });
  if (cancelled) {
    return <CenteredCardLayout media={{ icon: "CircleAlert", tone: "warn" }} title={t`Payment cancelled`}
      body={token ? t`Nothing was charged. You can go back to the payment and try again, or pay the space another way.`
        : t`Nothing was charged. Use the link in your email to pay online again, or pay the space another way.`}
      primary={token ? { label: t`Back to the payment`, href: `/pay/${encodeURIComponent(token)}` } : { label: t`Go home`, href: "/" }} state={{ status: "ready" }} />;
  }
  const data = link.data;
  if (data && settledPayment(data.status)) {
    const amount = formatMoney(data.amount, data.currency);
    return <CenteredCardLayout media={{ icon: "CheckCircle", tone: "success" }} eyebrow={data.makerspace} title={t`Paid ${ph({ amount })}`}
      body={<div className="grid gap-1"><p>{t`Paid ${ph({ amount })} for ${ph({ label: data.label })}. Nothing more to pay.`}</p>
        {data.reference ? <p className="text-sm text-muted">{t`Reference ${ph({ reference: data.reference })}`}</p> : null}</div>}
      primary={payLinkHome(data, mode)} state={{ status: "ready" }} />;
  }
  return <CenteredCardLayout media={{ icon: "CheckCircle", tone: "success" }} eyebrow={data?.makerspace} title={t`Thank you`}
    body={t`Your payment is being confirmed by the provider. You can close this page.`}
    state={token && link.isLoading ? { status: "loading" } : { status: "ready" }}
    content={data ? <button type="button" className="desk-button" disabled={link.isFetching} onClick={() => { void link.refetch(); }}>{t`Refresh`}</button> : null}
    primary={data ? payLinkHome(data, mode) : { label: t`Go home`, href: "/" }} />;
}
