import { t } from "@lingui/core/macro";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ThemeToggle } from "../../components/ThemeToggle";
import { RouteLink } from "../../components/ui/RouteLink";
import { EmptyState, ErrorText, PagePager } from "../../components/ui";
import { LogoLoader } from "../../components/LogoLoader";
import { logout, memberRequest, StructuredApiError } from "../../lib/api";
import { MemberPaymentRows } from "./MemberPayments";
import { usePaymentHistory } from "./usePaymentHistory";
import { eligibilityMessage } from "../../lib/eligibilityCopy";
import { MemberCheckoutReturn } from "./MemberCheckoutReturn";
import { memberPaymentErrorText } from "./memberPaymentErrors";
import { accountStatusRefusal, isRetryable, isSurfaceOff } from "../../lib/api/errors";
import { requireUrl, safeExternalUrl } from "../../lib/urlSafety";

export function isRestrictedAccount(error: unknown) {
  return error instanceof StructuredApiError && error.status === 401
    && ["account_restricted", "account_suspended"].includes(error.code ?? "");
}

/** A limited session keeps access to its own charges, its own data and sign-out. Restricted borrowers can also return loans. */
export function RestrictedPayments({ makerspaceId, name, slug, accessError }: {
  makerspaceId: number; name: string; slug?: string; accessError?: unknown;
}) {
  const currentLoansHref = makerspaceId > 0 && accountStatusRefusal(accessError) === "restricted"
    ? `${slug ? `/m/${slug}` : ""}/member/loans/history` : undefined;
  const ownDataHref = makerspaceId > 0 ? `${slug ? `/m/${encodeURIComponent(slug)}` : ""}/member/your-data` : undefined; // decision 2362
  const client = useQueryClient();
  const [signOutError, setSignOutError] = useState(false);
  const base = `/member/makerspaces/${makerspaceId}/payments`;
  const key = ["member", "restricted-payments", makerspaceId];
  const payments = usePaymentHistory(makerspaceId, key, makerspaceId >= 0);
  const checkout = useMutation({
    mutationFn: (id: number) => memberRequest<{ checkout_url: string }>(`${base}/${id}/checkout`, { method: "POST" }),
    onSuccess: data => { window.location.assign(requireUrl(safeExternalUrl(data.checkout_url), t`The checkout address is invalid.`)); },
    onSettled: () => { void client.invalidateQueries({ queryKey: key }); },
  });
  const signOut = async () => {
    setSignOutError(false);
    try { await logout("person"); window.location.reload(); }
    catch { setSignOutError(true); client.clear(); }
  };
  return <main className="mx-auto grid w-full max-w-3xl gap-5 p-4 sm:p-6">
    <header className="flex min-w-0 flex-wrap items-center justify-between gap-3">
      <h1 className="title-page break-words">{t`Payments`} · {name}</h1>
      <div className="flex items-center gap-2"><ThemeToggle variant="icon" />
        <button className="desk-button" onClick={() => void signOut()}>{t`Sign out`}</button></div>
    </header>
    <p className="text-sm text-muted">{eligibilityMessage(accessError) ?? t`You can view and pay your own charges. Contact the space for help with your access.`}</p>
    {currentLoansHref ? <RouteLink className="desk-button w-fit" href={currentLoansHref}>{t`View current loans`}</RouteLink> : null}
    {ownDataHref ? <RouteLink className="desk-button w-fit" href={ownDataHref}>{t`Your data`}</RouteLink> : null}
    <MemberCheckoutReturn />
    {makerspaceId < 0 ? <div role="alert"><p>{t`Couldn't load your makerspace. Try again.`}</p>
      <button className="desk-button mt-3" onClick={() => window.location.reload()}>{t`Retry`}</button></div>
      : payments.isLoading ? <LogoLoader label={t`Loading payments...`} size={48} />
      : payments.error ? <div role="alert"><p>{payments.error instanceof StructuredApiError && payments.error.status === 404 && (payments.error.code === "not_found" || payments.error.body.detail === "Not found.") ? payments.error.message : memberPaymentErrorText(payments.error)}</p>
        {isRetryable(payments.error) ? <button className="desk-button mt-3" onClick={() => void payments.refetch()}>{t`Retry`}</button> : null}</div>
      : payments.data?.results.length ? <><MemberPaymentRows makerspaceId={makerspaceId} payments={payments.data.results} refunds morePages={Boolean(payments.data?.next || payments.data?.previous)}
        checkoutPaymentId={checkout.isPending ? checkout.variables : undefined} onCheckout={id => checkout.mutate(id)} /><PagePager {...payments.pager} /></>
      : <EmptyState message={t`Nothing to pay. You are all settled.`} />}
    {checkout.error ? <ErrorText message={isSurfaceOff(checkout.error) || (checkout.error instanceof StructuredApiError && checkout.error.status === 404 && (checkout.error.code === "not_found" || !checkout.error.code)) ? checkout.error.message : memberPaymentErrorText(checkout.error)}
      onRetry={!payments.error && isRetryable(checkout.error) && checkout.variables !== undefined ? () => checkout.mutate(checkout.variables!) : undefined} /> : null}
    {signOutError ? <p role="alert" className="text-sm text-danger">{t`Couldn't sign out. Try again.`}</p> : null}
  </main>;
}
