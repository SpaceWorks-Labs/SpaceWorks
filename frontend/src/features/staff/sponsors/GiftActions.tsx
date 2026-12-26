import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { ActionControl, StatusPill } from "../../../components/ui";
import { formatMoney } from "../../../lib/money";
import { formatDate } from "../../../lib/format";
import { SETTLEMENT_METHODS } from "../paymentsApi";
import { GIFT_STATUS, donationStaffApi, invalidateFundraising, type StaffDonation } from "./staffDonationsApi";
import { fundraisingError } from "./staffSponsorsApi";
import { StructuredApiError } from "../../../lib/api/errors";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { DateBox } from "../../../components/ui/DateBox";
import { useUnsavedWork } from "../../../lib/unsavedWork";

type Mode = "cancel" | "return" | "received" | null;
// The receipt's received time defaults to now, in the browser's local wall clock for the datetime-local input.
const localNow = () => new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 16);

/** One gift's status and what its owner may do: receipts, settling, a paid claim, cancel or return. */
export function GiftActions({ makerspaceId, gift, canRecord, taxOn }: {
  makerspaceId: number; gift: StaffDonation; canRecord: boolean; taxOn: boolean;
}) {
  const client = useQueryClient();
  const [mode, setMode] = useState<Mode>(null);
  const [reason, setReason] = useState("");
  const [method, setMethod] = useState("cash");
  const [reference, setReference] = useState("");
  useUnsavedWork(mode === "received" ? Boolean(reference) : mode !== null && Boolean(reason));
  const [receivedAt, setReceivedAt] = useState(localNow);
  const receivedValid = !Number.isNaN(new Date(receivedAt).getTime());
  const refresh = () => invalidateFundraising(client, makerspaceId);
  const cancel = useMutation({
    mutationFn: (reason: string) => donationStaffApi.cancel(makerspaceId, gift.id, reason),
    onSuccess: refresh,
    onError: error => {
      if (error instanceof StructuredApiError && error.status === 409 && error.code === "donation_already_paid") {
        setMode(null);
        refresh();
      }
    },
  });
  const back = useMutation({ mutationFn: (reason: string) => donationStaffApi.openReturn(makerspaceId, gift.id, reason), onSuccess: refresh });
  const received = useMutation({ mutationFn: () => donationStaffApi.markReceived(makerspaceId, gift.payment_id!, {
    method, reference, received_at: new Date(receivedAt).toISOString() }), onSuccess: refresh });
  const claim = useMutation({ mutationFn: (confirm: boolean) => donationStaffApi.decideClaim(makerspaceId, gift.id, confirm),
    onSuccess: refresh });
  const reissue = useMutation({ mutationFn: () => donationStaffApi.reissue(makerspaceId, gift.id), onSuccess: refresh });
  const pdf = useMutation({ mutationFn: () => donationStaffApi.taxReceipt(makerspaceId, gift) });
  const error = cancel.error || back.error || received.error || claim.error || reissue.error || pdf.error;
  const toggle = (next: Mode) => setMode(mode === next ? null : next);
  const pending = gift.status === "pending";
  const amount = formatMoney(gift.amount, gift.currency), donor = gift.donor_name || t`the giver`;
  return <div className="grid justify-items-end gap-2">
    <StatusPill label={GIFT_STATUS[gift.status].label} tone={GIFT_STATUS[gift.status].tone} />
    {gift.open_claim ? <p className="text-xs text-muted">{t`Giver says they paid: reference ${ph({ reference: gift.open_claim.reference })} on ${ph({ paidOn: formatDate(`${gift.open_claim.paid_on}T00:00:00`) })}`}</p> : null}
    <div className="flex flex-wrap justify-end gap-2">
      {taxOn && gift.tax_receipt_number ? <button type="button" className="desk-button-ghost" disabled={pdf.isPending}
        onClick={() => pdf.mutate()}>{t`Tax receipt`}</button> : null}
      {canRecord && gift.status === "paid" ? <button type="button" className="desk-button-ghost" disabled={reissue.isPending}
        onClick={() => reissue.mutate()}>{t`Send receipt again`}</button> : null}
      {canRecord && pending && gift.open_claim ? <>
        <ActionControl action={{ label: t`Confirm payment`, disabled: claim.isPending, onClick: () => claim.mutate(true),
          confirm: { title: t`Confirm that the money arrived?`, message: t`${amount} from ${donor} is recorded as received and the receipt is sent. Check your account first.`, confirmLabel: t`Money received` } }} />
        <ActionControl action={{ label: t`Reject claim`, tone: "danger", disabled: claim.isPending, onClick: () => claim.mutate(false),
          confirm: { title: t`Reject this claim?`, message: t`The gift of ${amount} from ${donor} stays unpaid.`, confirmLabel: t`Reject this claim` } }} />
      </> : null}
      {canRecord && pending && gift.payment_id && !gift.open_claim ? <button type="button" className="desk-button-ghost"
        aria-expanded={mode === "received"} onClick={() => toggle("received")}>{t`Mark received`}</button> : null}
      {canRecord && pending ? <button type="button" className="desk-button-ghost"
        aria-expanded={mode === "cancel"} onClick={() => toggle("cancel")}>{t`Cancel`}</button> : null}
      {canRecord && gift.status === "paid" ? <button type="button" className="desk-button-ghost"
        aria-expanded={mode === "return"} onClick={() => toggle("return")}>{t`Return…`}</button> : null}
    </div>
    {mode === "received" ? <form className="flex flex-wrap items-end justify-end gap-2" aria-label={t`Mark this gift received`}
      onSubmit={event => { event.preventDefault(); received.mutate(undefined, { onSuccess: () => setMode(null) }); }}>
      <label className="grid gap-1 text-sm font-semibold text-ink">{t`How it was paid`}<select className="desk-input" value={method}
        onChange={event => setMethod(event.target.value)}>{SETTLEMENT_METHODS.map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label>
      <label className="grid gap-1 text-sm font-semibold text-ink">{t`Reference (optional)`}<input className="desk-input" maxLength={64}
        value={reference} onChange={event => setReference(event.target.value)} /></label>
      <label className="grid gap-1 text-sm font-semibold text-ink">{t`Received`}<DateBox className="desk-input" type="datetime-local" required
        value={receivedAt} onChange={event => setReceivedAt(event.target.value)} /></label>
      <button type="submit" className="desk-button" disabled={received.isPending || !receivedValid}>
        {received.isPending ? t`Saving…` : t`Record as received`}</button>
    </form> : null}
    {mode === "cancel" || mode === "return" ? <form className="flex flex-wrap items-end justify-end gap-2"
      aria-label={mode === "cancel" ? t`Cancel this gift` : t`Return this gift`}
      onSubmit={event => { event.preventDefault(); (mode === "cancel" ? cancel : back).mutate(reason, { onSuccess: () => setMode(null) }); }}>
      <label className="grid gap-1 text-sm font-semibold text-ink">{mode === "cancel" ? t`Why cancel? (optional)` : t`Why return it?`}
        <input className="desk-input" maxLength={500} required={mode === "return"} value={reason}
          onChange={event => setReason(event.target.value)} /></label>
      <button type="submit" className="desk-button" disabled={cancel.isPending || back.isPending}>
        {mode === "cancel" ? t`Cancel gift` : t`Open refund case`}</button>
    </form> : null}
    {back.isSuccess ? <LiveStatus className="text-xs text-muted">{t`Refund case opened. Decide it under Refunds.`}</LiveStatus> : null}
    {reissue.isSuccess ? <LiveStatus className="text-xs text-muted">{t`Receipt sent again.`}</LiveStatus> : null}
    {error ? <p role="alert" className="text-xs text-danger">{fundraisingError(error)}</p> : null}
  </div>;
}
