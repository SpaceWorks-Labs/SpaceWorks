import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { EmptyState, ErrorBlock } from "../../../components/ui";
import { PagePager } from "../../../components/ui/PagePager";
import { NoteDialog } from "../../finance/NoteDialog";
import { MAKER_CHECKER_NOTICE } from "../PaymentReconcileActions";
import { formatMoney, invalidatePaymentViews, settlementMethodLabel } from "../paymentsApi";
import { areaErrorText, areaKeys, areaPaymentsApi, type AreaClaim } from "./areaPaymentsApi";
import { LogoLoader } from "../../../components/LogoLoader";
import { isRetryable } from "../../../lib/api/errors";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { useStepBackPage } from "../../../lib/useStepBackPage";

/**
 * Decision 242(b): members' "I paid" claims on the caller's own-area charges. Confirming writes the
 * receipt (or, with the two-person check on, proposes it for a second `record_payment` holder);
 * "Not received" rejects the claim with an optional note to the payer.
 */
export function AreaClaimsList({ makerspaceId, area }: { makerspaceId: number; area?: string }) {
  const client = useQueryClient();
  const [message, setMessage] = useState("");
  const [page, setPage] = useState(1);
  const [rejecting, setRejecting] = useState<AreaClaim | null>(null);
  const claims = useQuery({ queryKey: [...areaKeys.claims(makerspaceId, area), page], queryFn: () => areaPaymentsApi.claims(makerspaceId, area, page), placeholderData: keepPreviousData });
  useStepBackPage(claims, page, setPage);
  const decide = useMutation({
    mutationFn: ({ claim, note }: { claim: AreaClaim; note?: string }) => note === undefined
      ? areaPaymentsApi.confirmClaim(makerspaceId, claim.id) : areaPaymentsApi.rejectClaim(makerspaceId, claim.id, note),
    onSuccess: (row) => {
      invalidatePaymentViews(client, makerspaceId);
      setMessage(row.status === "awaiting_confirmation" ? MAKER_CHECKER_NOTICE
        : row.status === "rejected" ? t`Marked as not received. The payer has been told.` : t`Payment confirmed and the receipt recorded.`);
    },
    onError: () => { setMessage(""); void claims.refetch(); },
  });
  if (claims.isLoading) return <LogoLoader label={t`Loading claims`} size={48} className="min-h-24 py-3" />;
  if (claims.error) return <ErrorBlock error={claims.error} resource={t`payment claims`} onRetry={isRetryable(claims.error) ? () => { void claims.refetch(); } : undefined} />;
  // Every claim on a charge the caller owns, in any of their areas (the server narrows the rows).
  const rows = claims.data?.results ?? [];
  return <section aria-labelledby="area-claims-heading" className="grid gap-3">
    <div className="grid gap-1">
      <h3 id="area-claims-heading" className="title-section">{t`People who say they paid`}</h3>
      <p className="text-sm text-muted">{t`Check the money reached your account before confirming. Confirming records the receipt. While a claim is open, online payment is paused for that member.`}</p>
    </div>
    {message ? <LiveStatus className="text-sm text-ink">{message}</LiveStatus> : null}
    {decide.error && !rejecting ? <p role="alert" className="text-sm text-danger">{areaErrorText(decide.error)}</p> : null}
    {!rows.length ? <EmptyState message={t`No one is waiting. Claims show up here when a payer tells you they paid.`} /> : null}
    <ul className="grid gap-2">{rows.map(claim => <li key={claim.id} className="grid gap-2 rounded-xl border border-line bg-panel p-3">
      <p className="font-semibold text-ink [overflow-wrap:anywhere]">{claim.subject_label || t`Charge ${ph({ paymentId: claim.payment_id })}`}
        {" · "}<span className="tabular-nums">{formatMoney(claim.amount, claim.currency)}</span></p>
      <p className="text-sm text-muted [overflow-wrap:anywhere]">{t`${ph({ settlementMethodLabel: settlementMethodLabel(claim.method) })} reference`}{" "}
        <span className="code-text">{claim.reference}</span>{t`, paid ${ph({ paidOn: claim.paid_on })}`}{claim.via_pay_link ? t` · through a pay link` : ""}</p>
      <div className="flex flex-wrap gap-2">
        <button type="button" className="desk-button" disabled={decide.isPending} onClick={() => decide.mutate({ claim })}>{t`Confirm payment`}</button>
        <button type="button" className="desk-button-ghost" disabled={decide.isPending} onClick={() => setRejecting(claim)}>{t`Not received`}</button>
      </div>
    </li>)}</ul>
    <PagePager page={page} setPage={setPage} count={claims.data?.count} next={claims.data?.next} disabled={claims.isFetching} />
    {rejecting ? <NoteDialog title={t`Not received`} label={t`Tell the payer why (optional)`} confirmLabel={t`Mark not received`}
      pending={decide.isPending} error={decide.error ? areaErrorText(decide.error) : undefined}
      onClose={() => { setRejecting(null); decide.reset(); }} onConfirm={note => decide.mutate({ claim: rejecting, note }, { onSuccess: () => setRejecting(null) })} /> : null}
  </section>;
}
