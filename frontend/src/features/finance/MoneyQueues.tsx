import { QueryErrors } from "../../components/ui/QueryErrors";
import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { Pagination, StatusPill } from "../../components/ui";
import { formatCalendarDate, formatDate } from "../../lib/format";
import { formatMoney } from "../staff/paymentsApi";
import { NoteDialog } from "./NoteDialog";
import { financeApi, financeError, financeKeys, invalidateFinance, words, type Claim, type Confirmation } from "./financeApi";
import { LiveStatus } from "../../components/ui/LiveStatus";

/** A payer's claim as one message with named parts (line-web-02-r2 F7). */
function claimText({ method, reference, paid_on, via_pay_link }: Claim) {
  const how = words(method);
  const paid = formatCalendarDate(paid_on);
  return via_pay_link ? t`${how} reference ${reference}, paid ${paid} · through a pay link` : t`${how} reference ${reference}, paid ${paid}`;
}

/**
 * Offline income waiting on staff: payers' "I've paid" claims, and settlements a colleague
 * recorded that need a second person (two-person check). Confirming writes the receipt.
 */
export function MoneyQueues({ makerspaceId, claimsOn }: { makerspaceId: number; claimsOn: boolean }) {
  const client = useQueryClient();
  const [message, setMessage] = useState("");
  const [claimPage, setClaimPage] = useState(1);
  const [confirmationPage, setConfirmationPage] = useState(1);
  const claims = useQuery({ queryKey: [...financeKeys.claims(makerspaceId, "submitted"), claimPage],
    queryFn: () => financeApi.claims(makerspaceId, "submitted", claimPage), enabled: claimsOn });
  const confirmations = useQuery({ queryKey: [...financeKeys.confirmations(makerspaceId), confirmationPage],
    queryFn: () => financeApi.confirmations(makerspaceId, confirmationPage) });
  const decideClaim = useMutation({
    mutationFn: ({ row, decision, note }: { row: Claim; decision: "confirm" | "reject"; note?: string }) =>
      financeApi.decideClaim(makerspaceId, row.id, decision, note),
    onSuccess: (row) => {
      if (claimPage > 1 && claims.data?.results.length === 1) setClaimPage(claimPage - 1);
      invalidateFinance(client, makerspaceId);
      setMessage(row.status === "awaiting_confirmation" ? t`Recorded. A second person now confirms it.`
        : row.status === "confirmed" ? t`Claim confirmed.` : t`Claim rejected.`); },
  });
  const decideRow = useMutation({
    mutationFn: ({ row, decision, note }: { row: Confirmation; decision: "confirm" | "reject"; note?: string }) =>
      financeApi.decideConfirmation(makerspaceId, row.id, decision, note),
    onSuccess: (row) => {
      if (confirmationPage > 1 && confirmations.data?.results.length === 1) setConfirmationPage(confirmationPage - 1);
      invalidateFinance(client, makerspaceId);
      setMessage(row.status === "confirmed" ? t`Settlement confirmed.` : t`Settlement rejected.`); },
  });
  const [rejecting, setRejecting] = useState<((note: string) => void) | null>(null);
  const reject = (apply: (note: string) => void) => setRejecting(() => apply);
  const error = decideClaim.error ?? decideRow.error;
  return <><QueryErrors queries={[claims, confirmations]} />{<div className="grid min-w-0 gap-6">
    {message ? <LiveStatus className="text-sm">{message}</LiveStatus> : null}
    {error ? <p role="alert" className="text-sm text-danger">{financeError(error)}</p> : null}
    {claimsOn ? <section className="grid gap-2" aria-labelledby="claims-heading">
      <h3 id="claims-heading" className="title-section">{t`Payers say they paid`}</h3>
      <p className="text-sm text-muted">{t`Check the transfer reached your account before confirming. Confirming records the receipt.`}</p>
      {claims.data?.count === 0 ? <p className="text-sm text-muted">{t`No claims waiting.`}</p> : null}
      <ul className="grid gap-2">{(claims.data?.results ?? []).map(row => <li key={row.id} className="grid gap-2 rounded-lg border border-line bg-panel p-3">
        <p className="font-semibold">{row.subject_label || t`Charge ${ph({ paymentId: row.payment_id })}`} · {formatMoney(row.amount, row.currency)}</p>
        <p className="text-sm text-muted">{claimText(row)}</p>
        <div className="flex flex-wrap gap-2">
          <button type="button" className="desk-button" disabled={decideClaim.isPending} onClick={() => decideClaim.mutate({ row, decision: "confirm" })}>{t`Confirm payment`}</button>
          <button type="button" className="desk-button-ghost" disabled={decideClaim.isPending} onClick={() => reject(note => decideClaim.mutate({ row, decision: "reject", note }))}>{t`Not received`}</button>
        </div>
      </li>)}</ul>
      {claims.data && claims.data.count > 24 ? <Pagination page={claimPage} totalPages={Math.ceil(claims.data.count / 24)} count={claims.data.count} pageSize={24} onChange={setClaimPage} /> : null}
    </section> : null}
    <section className="grid gap-2" aria-labelledby="checker-heading">
      <h3 id="checker-heading" className="title-section">{t`Waiting for a second person`}</h3>
      <p className="text-sm text-muted">{t`The person who recorded a settlement can't confirm it themselves.`}</p>
      {confirmations.error ? <p role="alert" className="text-sm text-danger">{financeError(confirmations.error)}</p> : null}
      {confirmations.data?.count === 0 ? <p className="text-sm text-muted">{t`Nothing waiting.`}</p> : null}
      <ul className="grid gap-2">{(confirmations.data?.results ?? []).map(row => <li key={row.id} className="grid gap-2 rounded-lg border border-line bg-panel p-3">
        <p className="font-semibold">{row.subject_label || t`Charge ${ph({ paymentId: row.payment_id })}`} · {formatMoney(row.amount, row.currency)}</p>
        <p className="text-sm text-muted">{row.reference ? t`${ph({ method: words(row.method) })} · ${ph({ reference: row.reference })} · received ${ph({ date: formatDate(row.received_at) })}` : t`${ph({ method: words(row.method) })} · received ${ph({ date: formatDate(row.received_at) })}`}</p>
        {row.proposed_by_me ? <StatusPill label={t`You recorded this`} tone="info" /> : <div className="flex flex-wrap gap-2">
          <button type="button" className="desk-button" disabled={decideRow.isPending} onClick={() => decideRow.mutate({ row, decision: "confirm" })}>{t`Confirm`}</button>
          <button type="button" className="desk-button-ghost" disabled={decideRow.isPending} onClick={() => reject(note => decideRow.mutate({ row, decision: "reject", note }))}>{t`Reject`}</button>
        </div>}
      </li>)}</ul>
      {confirmations.data && confirmations.data.count > 24 ? <Pagination page={confirmationPage} totalPages={Math.ceil(confirmations.data.count / 24)} count={confirmations.data.count} pageSize={24} onChange={setConfirmationPage} /> : null}
    </section>
    {rejecting ? <NoteDialog title={t`Reject`} label={t`Tell the payer why (optional)`} confirmLabel={t`Reject`}
      onConfirm={note => { rejecting(note); setRejecting(null); }} onClose={() => setRejecting(null)} /> : null}
  </div>}</>;
}
