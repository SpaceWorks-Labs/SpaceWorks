import { ph, t } from "@lingui/core/macro";
import { useEffect, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useParams, useSearchParams } from "react-router-dom";

import { CenteredCardLayout } from "../../components/layouts";
import { StructuredApiError } from "../../lib/api";
import { safeExternalUrl } from "../../lib/urlSafety";
import { formatMoney } from "../../lib/money";
import { formatDateTime } from "../../lib/format";
import { tenantPath, useOptionalTenant } from "../../lib/tenant";
import { memberPaymentErrorText } from "../members/memberPaymentErrors";
import { OfflinePayment, type OfflineCollection } from "../members/MemberPaymentOffline";
import { payLinkRequest } from "./financeApi";
import { isRetryable } from "../../lib/api/errors";

type PayLink = OfflineCollection & {
  makerspace: string; label: string; amount: string; currency: string; status: string; expires_at: string;
  online_available: boolean;
  /** persona-fx-public F10: the space's home, and the number staff find a settled charge by. */
  makerspace_slug?: string; reference?: string | null;
};

/** A pay link: what is owed and to whom, never who owes it. Pay online or tell the space you paid. */
export function PayLinkPage() {
  const { token = "" } = useParams();
  const mode = useOptionalTenant()?.mode ?? "central";
  const [search] = useSearchParams();
  const link = useQuery({ queryKey: ["pay-link", token], queryFn: () => payLinkRequest<PayLink>(encodeURIComponent(token)),
    retry: false, enabled: token !== "complete" });
  // UIUX-AUDIT-1.0.0 (UX-A): checkout opens in this same tab, where window.close() does nothing, so the return
  // page offers a real way on. Pay online stays busy while the browser leaves, so a second click opens no second session.
  const checkout = useMutation({
    mutationFn: async () => {
      const data = await payLinkRequest<{ checkout_url: string }>(`${encodeURIComponent(token)}/checkout`, { method: "POST" });
      const url = safeExternalUrl(data.checkout_url);
      if (!url) throw new Error(t`The checkout address is invalid.`);
      return url;
    },
    onSuccess: url => { setLeaving(true); window.location.assign(url); },
  });
  const [leaving, setLeaving] = useState(false);
  useEffect(() => {
    const restore = (event: PageTransitionEvent) => { if (event.persisted) setLeaving(false); };
    window.addEventListener("pageshow", restore);
    return () => window.removeEventListener("pageshow", restore);
  }, []);
  const claim = useMutation({
    mutationFn: (body: { reference: string; paid_on: string }) =>
      payLinkRequest(`${encodeURIComponent(token)}/claim`, { method: "POST", body: JSON.stringify(body) }),
    onSuccess: () => { void link.refetch(); },
  });
  // The provider returns BOTH outcomes to /pay/complete; a cancelled checkout must not read as paid.
  if (token === "complete" && search.get("checkout") === "cancelled") {
    return <CenteredCardLayout media={{ icon: "CircleAlert", tone: "warn" }} title={t`Payment cancelled`}
      body={t`Nothing was charged. Use the link in your email to pay online again, or pay the space another way.`}
      primary={{ label: t`Go home`, href: "/" }} state={{ status: "ready" }} />;
  }
  if (token === "complete") {
    return <CenteredCardLayout media={{ icon: "CheckCircle", tone: "success" }} title={t`Thank you`}
      body={t`Your payment is being confirmed by the provider. You can close this page.`}
      primary={{ label: t`Go home`, href: "/" }} state={{ status: "ready" }} />;
  }
  const gone = link.error instanceof StructuredApiError && link.error.status === 404;
  if (gone) {
    return <CenteredCardLayout media={{ icon: "CircleAlert", tone: "warn" }} title={t`This payment link has expired`}
      body={t`Ask the space for a new link.`} primary={{ label: t`Go home`, href: "/" }} state={{ status: "ready" }} />;
  }
  const data = link.data;
  const paid = data && data.status !== "pending";
  const settled = data?.status === "paid_online" || data?.status === "paid_offline";
  const amount = data ? formatMoney(data.amount, data.currency) : "";
  const home = data?.makerspace_slug ? { label: t`Go to ${ph({ makerspace: data.makerspace })}`, href: tenantPath(mode, data.makerspace_slug) } : { label: t`Done`, href: "/" };
  return <CenteredCardLayout eyebrow={data?.makerspace} title={data ? t`Pay ${ph({ amount: formatMoney(data.amount, data.currency) })}` : t`Payment`}
    state={link.isLoading ? { status: "loading" } : link.error ? { status: "error", error: t`Couldn't open this link.`,
      onRetry: isRetryable(link.error) ? () => { void link.refetch(); } : undefined } : { status: "ready" }}
    body={data ? <div className="grid gap-1">
      <p>{settled ? t`Paid ${ph({ amount })} for ${ph({ label: data.label })}. Nothing more to pay.` : paid ? t`This charge no longer needs paying.` : t`For ${ph({ label: data.label })}.`}</p>
      {!paid ? <p><time dateTime={data.expires_at}>{t`Pay by ${ph({ payBy: formatDateTime(data.expires_at, { dateStyle: "medium", timeStyle: "short" }) })}`}</time></p> : null}
      {paid && data.reference ? <p className="text-sm text-muted">{t`Reference ${ph({ reference: data.reference })}`}</p> : null}
    </div> : null}
    content={data && !paid ? <OfflinePayment offline={data} onClaim={body => claim.mutate(body)} pending={claim.isPending}
      error={claim.error} /> : null}
    primary={data?.online_available && !paid
      ? { label: t`Pay online`, onClick: () => checkout.mutate(), pending: checkout.isPending || leaving, pendingLabel: t`Opening checkout…` }
      : home}
    footer={checkout.error ? <p role="alert" className="text-sm text-danger">{memberPaymentErrorText(checkout.error)}</p> : null}
  />;
}
