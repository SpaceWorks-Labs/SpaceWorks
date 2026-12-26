import { t } from "@lingui/core/macro";
import { useState } from "react";
import { usePayoutCommand } from "./api";
import type { FinanceScope, Payout, PayoutDetail } from "./types";
import { permits } from "./types";
import { ConfirmDialog } from "../../../components/ui/ConfirmDialog";
import { money, reasonIsValid } from "./format";
import { StructuredApiError } from "../../../lib/api/errors";
import { ReasonCodeField } from "./ReasonCodeField";
import { useUnsavedWork } from "../../../lib/unsavedWork";

export function CancelObligation({ scope, payout, poolVersion }: {
  scope: FinanceScope; payout: Payout & Pick<PayoutDetail, "reason_codes">; poolVersion?: number;
}) {
  const [reason, setReason] = useState("");
  const [note, setNote] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [review, setReview] = useState(false);
  const closeRemainder = payout.effective_paid_minor > 0 && permits(payout, "close_remainder");
  const mutation = usePayoutCommand(scope, payout.id, "cancel", closeRemainder ? t`The unpaid remainder was closed.` : t`The unpaid obligation was cancelled.`);
  const canCancel = permits(payout, "cancel_unpaid");
  const eligible = payout.state === "open" && payout.remaining_minor > 0 &&
    (payout.effective_paid_minor === 0 ? canCancel : closeRemainder) && payout.current_revision_sequence !== null &&
    (payout.coordination_state === "detached" || Number.isSafeInteger(poolVersion) && poolVersion! > 0);
  useUnsavedWork((canCancel || closeRemainder) && Boolean(reason || note));
  if (!canCancel && !closeRemainder) return null;
  const label = closeRemainder ? t`Close unpaid remainder` : t`Cancel unpaid obligation`;
  const remainder = money(payout.remaining_minor, payout.currency);
  return <section className="grid gap-3 rounded-2xl border border-line p-5" aria-label={label}>
    <h2 className="font-semibold">{label}</h2><p>{closeRemainder
      ? t`This closes the remaining ${remainder} and keeps the recorded payouts and receipts.`
      : t`This closes the liability and preserves its decision and receipt history. Any retention hold remains in effect.`}</p>
    <ReasonCodeField label={t`Reason code`} value={reason} onChange={setReason} codes={payout.reason_codes?.cancel} />
    <label className="grid gap-1">{t`Finance explanation`}<textarea className="desk-input" maxLength={5000} value={note} onChange={event => setNote(event.target.value)} /></label>
    <label className="flex min-h-11 items-center gap-3"><input type="checkbox" checked={confirmed} onChange={event => setConfirmed(event.target.checked)} />{closeRemainder
      ? t`I confirm the unpaid remainder should be closed.` : t`I confirm this unpaid obligation should be cancelled.`}</label>
    <button className="desk-button-danger-outline min-h-11" type="button" disabled={!eligible || !confirmed || !note.trim() || !reasonIsValid(reason) || mutation.isPending}
      onClick={() => setReview(true)}>{label}</button>
    <ConfirmDialog open={review} title={closeRemainder ? t`Close the unpaid remainder?` : t`Cancel this unpaid obligation?`}
      confirmLabel={closeRemainder ? t`Confirm closure` : t`Confirm cancellation`} cancelLabel={t`Keep obligation`}
      tone="danger" safePrimary pending={mutation.isPending}
      message={closeRemainder ? t`The recorded payouts remain in the ledger. Finance closes the remaining ${remainder}.`
        : t`This closes the unpaid liability and preserves the original financial decision, receipts and retention holds. It cannot be revived by recording a payout.`}
      onCancel={() => { if (!mutation.isPending) setReview(false); }} onConfirm={() => {
        if (!eligible || mutation.isPending) return;
        mutation.mutate({ expected_version: payout.version, expected_revision_sequence: payout.current_revision_sequence!,
          expected_pool_version: payout.coordination_state === "attached" ? poolVersion! : null, reason_code: reason, note },
          { onSuccess: () => { setReview(false); setReason(""); setNote(""); setConfirmed(false); } });
      }} />
    {!eligible ? <p className="text-sm text-muted">{closeRemainder ? t`Closing the remainder requires the current obligation and budget versions.`
      : t`Cancellation requires an unpaid open obligation and its current budget version when attached.`}</p> : null}
    {mutation.error ? <p role="alert">{mutation.error instanceof StructuredApiError && mutation.error.detail ? mutation.error.detail
      : t`Cancellation failed. Reload current versions and confirm your recent finance authentication.`}</p> : null}
  </section>;
}
