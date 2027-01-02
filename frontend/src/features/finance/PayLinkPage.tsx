import { ph, t } from "@lingui/core/macro";
import { useEffect, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useParams, useSearchParams } from "react-router-dom";

import { CenteredCardLayout } from "../../components/layouts";
import { StructuredApiError } from "../../lib/api";
import { safeExternalUrl } from "../../lib/urlSafety";
import { formatMoney } from "../../lib/money";
import { formatDateTime } from "../../lib/format";
import { useOptionalTenant } from "../../lib/tenant";
import { memberPaymentErrorText } from "../members/memberPaymentErrors";
import { OfflinePayment, type OfflineCollection } from "../members/MemberPaymentOffline";
import { payLinkRequest } from "./financeApi";
import { isRetryable } from "../../lib/api/errors";
import { PayLinkComplete, payLinkHome, rememberCheckoutToken, settledPayment } from "./PayLinkComplete";
import { agreeToLeave } from "../../lib/unsavedWork";

export type PayLink = OfflineCollection & {
  makerspace: string; label: string; amount: string; currency: string; status: string; expires_at: string;
  online_available: boolean;
  /** persona-fx-public F10: the space's home, and the number staff find a settled charge by. */
  makerspace_slug?: string; reference?: string | null;
  /** persona-fx-public r3 F1: matches the `attempt` in this charge's checkout return address. */
  attempt?: string;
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
    onSuccess: url => { rememberCheckoutToken(token); setLeaving(true); agreeToLeave(); window.location.assign(url); },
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
  if (token === "complete") return <PayLinkComplete cancelled={search.get("checkout") === "cancelled"} attempt={search.get("attempt") ?? ""} />;
  const gone = link.error instanceof StructuredApiError && link.error.status === 404;
  if (gone) {
    return <CenteredCardLayout media={{ icon: "CircleAlert", tone: "warn" }} title={t`This payment link has expired`}
      body={t`If you have an account, sign in to see and pay your charges. Otherwise ask the space for a new link.`} primary={{ label: t`Go home`, href: "/" }} state={{ status: "ready" }} />;
  }
  const data = link.data;
  const paid = data && data.status !== "pending";
  const settled = settledPayment(data?.status);
  const amount = data ? formatMoney(data.amount, data.currency) : "";
  const home = data ? payLinkHome(data, mode) : { label: t`Done`, href: "/" };
  // r2 F4: only an open charge is headed "Pay"; a settled one says it is paid, one that no longer needs paying is neutral.
  const title = !data ? t`Payment` : settled ? t`Paid ${ph({ amount })}` : paid ? t`Payment` : t`Pay ${ph({ amount })}`;
  return <CenteredCardLayout eyebrow={data?.makerspace} title={title}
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
