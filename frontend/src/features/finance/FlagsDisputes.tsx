import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Scale } from "lucide-react";

import { ConfirmDialog, Field, Pagination, StatusPill } from "../../components/ui";
import type { Tone } from "../../components/ui/types";
import { formatMoney } from "../staff/paymentsApi";
import { formatDate } from "../../lib/format";
import { useStepBackPage } from "../../lib/useStepBackPage";
import { invalidateRefundViews } from "../staff/refunds/refundsApi";
import { NoteDialog } from "./NoteDialog";
import { financeApi, financeError, financeKeys, invalidateFinance, type CaptureFlag, type Dispute } from "./financeApi";
import { LiveStatus } from "../../components/ui/LiveStatus";

const FLAG_TEXT: Record<CaptureFlag["kind"], string> = {
  late: t`Paid after the charge was cancelled`, duplicate: t`Paid a second time`, mismatch: t`Paid a different amount`,
};
const DISPUTE_TONE: Record<Dispute["status"], Tone> = {
  open: "danger", under_review: "warn", won: "success", lost: "danger", closed: "neutral",
};
const DISPUTE_TEXT: Record<Dispute["status"], string> = {
  open: t`Needs response`, under_review: t`Under review`, won: t`Won`, lost: t`Lost`, closed: t`Closed`,
};

// Named placeholders, no case change inside a message, and the evidence deadline as a date, not ISO text
// (line-web-02-r2 F7, P6-F10).
function flagText(flag: CaptureFlag) {
  const kind = FLAG_TEXT[flag.kind];
  const received = flag.captured_amount ? formatMoney(flag.captured_amount, flag.captured_currency || flag.charge_currency)
    : flag.captured_currency.toUpperCase();
  const charged = formatMoney(flag.charge_amount, flag.charge_currency);
  const provider = flag.provider;
  return t`${kind}: ${received} received for a ${charged} charge (${provider}).`;
}

function disputeText({ amount, currency, provider, reason, evidence_due_at }: Dispute) {
  const money = formatMoney(amount, currency);
  const due = evidence_due_at ? formatDate(evidence_due_at) : "";
  if (reason) return due ? t`${money} · ${provider} · ${reason} · respond by ${due}` : t`${money} · ${provider} · ${reason}`;
  return due ? t`${money} · ${provider} · respond by ${due}` : t`${money} · ${provider}`;
}

/** Online money that arrived unexpectedly. Its receipt waits for a decision; nothing is refunded here. */
export function FlagsSection({ makerspaceId }: { makerspaceId: number }) {
  const client = useQueryClient();
  const [done, setDone] = useState("");
  const [page, setPage] = useState(1);
  const [confirm, setConfirm] = useState<{ flag: CaptureFlag; resolution: "issue_received" | "refund_case" } | null>(null);
  const flags = useQuery({ queryKey: [...financeKeys.flags(makerspaceId), page], queryFn: () => financeApi.flags(makerspaceId, page) });
  const leaving = useStepBackPage(flags, page, setPage);
  const resolve = useMutation({
    mutationFn: ({ flag, resolution, note }: { flag: CaptureFlag; resolution: string; note?: string }) =>
      financeApi.resolveFlag(makerspaceId, flag.id, { resolution, note }),
    onSuccess: (_data, { resolution }) => {
      if (resolution === "refund_case") invalidateRefundViews(client, makerspaceId);
      else invalidateFinance(client, makerspaceId);
      setConfirm(null); setDone(t`Decision saved.`);
    },
  });
  const [acknowledging, setAcknowledging] = useState<CaptureFlag | null>(null);
  const acknowledge = (flag: CaptureFlag) => { resolve.reset(); setAcknowledging(flag); };
  const confirmCurrency = (confirm?.flag.captured_currency || confirm?.flag.charge_currency || "").toUpperCase();
  const captured = confirm?.flag.captured_amount ? formatMoney(confirm.flag.captured_amount, confirmCurrency) : "";
  const confirmAmount = captured
    ? t`${captured} (${confirmCurrency})`
    : t`the amount the provider received`;
  return <div className="grid min-w-0 gap-3">
    <p className="text-sm text-muted">{t`The money is already with the provider. Issue the receipt on what arrived, open a refund case for someone to approve, or note what happened.`}</p>
    {done ? <LiveStatus className="text-sm">{done}</LiveStatus> : null}
    {(flags.error && !leaving) || (resolve.error && !acknowledging && !confirm) ? <p role="alert" className="text-sm text-danger">{financeError(leaving ? resolve.error : flags.error ?? resolve.error)}</p> : null}
    {flags.data?.count === 0 ? <p className="text-sm text-muted">{t`No unexpected payments to decide.`}</p> : null}
    <ul className="grid gap-2">{(flags.data?.results ?? []).map(flag => <li key={flag.id} className="grid gap-2 rounded-lg border border-line bg-panel p-3">
      <p className="font-semibold">{flag.subject_label || t`Charge ${ph({ paymentId: flag.payment_id })}`}</p>
      <p className="text-sm">{flagText(flag)}</p>
      <div className="flex flex-wrap gap-2">
        {flag.kind !== "duplicate" && flag.captured_amount ? <button type="button" className="desk-button" disabled={resolve.isPending}
          onClick={() => { resolve.reset(); setConfirm({ flag, resolution: "issue_received" }); }}>{t`Issue receipt on what arrived`}</button> : null}
        <button type="button" className="desk-button-ghost" disabled={resolve.isPending} onClick={() => { resolve.reset(); setConfirm({ flag, resolution: "refund_case" }); }}>{t`Open a refund case`}</button>
        <button type="button" className="desk-button-ghost" disabled={resolve.isPending} onClick={() => acknowledge(flag)}>{t`Note what happened`}</button>
      </div>
    </li>)}</ul>
    {flags.data && flags.data.count > 24 ? <Pagination page={page} totalPages={Math.ceil(flags.data.count / 24)} count={flags.data.count} pageSize={24} onChange={setPage} /> : null}
    <ConfirmDialog open={confirm !== null} pending={resolve.isPending}
      title={confirm?.resolution === "issue_received" ? t`Issue a receipt?` : t`Open a refund case?`}
      message={confirm?.resolution === "issue_received"
        ? t`This issues a numbered receipt for ${confirmAmount} and resolves the flag permanently.`
        : t`This resolves the flag and opens a case for ${confirmAmount}. A separate approval is required to refund the money.`}
      confirmLabel={confirm?.resolution === "issue_received" ? t`Issue receipt` : t`Open refund case`}
      error={resolve.error} onCancel={() => { setConfirm(null); resolve.reset(); }}
      onConfirm={() => { if (confirm) resolve.mutate(confirm); }} />
    {acknowledging ? <NoteDialog title={t`Note what happened`} required confirmLabel={t`Save note`}
      label={t`What happened, for example where the money was refunded?`}
      pending={resolve.isPending} error={resolve.error ? financeError(resolve.error) : undefined}
      onConfirm={note => resolve.mutate({ flag: acknowledging, resolution: "acknowledged", note }, { onSuccess: () => setAcknowledging(null) })}
      onClose={() => { setAcknowledging(null); resolve.reset(); }} /> : null}
  </div>;
}

/** Chargebacks reported by Stripe or Razorpay: a record with its status, never an action. */
export function DisputesSection({ makerspaceId }: { makerspaceId: number }) {
  const [page, setPage] = useState(1);
  const [status, setStatus] = useState("open");
  const disputes = useQuery({ queryKey: [...financeKeys.disputes(makerspaceId), status, page], queryFn: () => financeApi.disputes(makerspaceId, page, status) });
  const leaving = useStepBackPage(disputes, page, setPage);
  return <div className="grid min-w-0 gap-3">
    <p className="text-sm text-muted">{t`Respond in your provider's dashboard. A dispute never cancels a booking or ticket and never refunds by itself.`}</p>
    <Field label={t`Show disputes`}><select className="desk-input" value={status} onChange={event => { setStatus(event.target.value); setPage(1); }}>
      <option value="open">{t`Needs response`}</option><option value="">{t`All disputes`}</option>
    </select></Field>
    {disputes.error && !leaving ? <p role="alert" className="text-sm text-danger">{financeError(disputes.error)}</p> : null}
    {disputes.data?.count === 0 ? <p className="text-sm text-muted">{t`No disputes.`}</p> : null}
    <ul className="grid gap-2">{(disputes.data?.results ?? []).map(row => <li key={row.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line bg-panel p-3">
      <div className="grid gap-1">
        <p className="flex items-center gap-2 font-semibold"><Scale aria-hidden="true" size={16} />{row.subject_label || t`Charge ${ph({ paymentId: row.payment_id })}`}</p>
        <p className="text-sm text-muted">{disputeText(row)}</p>
      </div>
      <StatusPill label={DISPUTE_TEXT[row.status]} tone={DISPUTE_TONE[row.status]} />
    </li>)}</ul>
    {disputes.data && disputes.data.count > 24 ? <Pagination page={page} totalPages={Math.ceil(disputes.data.count / 24)} count={disputes.data.count} pageSize={24} onChange={setPage} /> : null}
  </div>;
}
