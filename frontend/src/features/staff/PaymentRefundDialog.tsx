import { t } from "@lingui/core/macro";
import { useState } from "react";
import { FlowLayout } from "../../components/layouts";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { EmptyState, Field, ListRow, RelativeTime, StatusPill } from "../../components/ui";
import {
  formatMoney,
  invalidatePaymentViews,
  refundErrorMessage,
  refundPayment,
  remainingRefundable,
  recordOfflineRefund,
  type PaymentRow,
} from "./paymentsApi";
import { RefundReceiptFields, useRefundReceipt } from "./RefundReceiptFields";
import { currencyExponent, paymentMethodLabel } from "../../lib/money";

// Client-side mirror of `PaymentRefundRequestSerializer` (positive, at most the currency's decimals) plus the
// balance rule the service enforces under the row lock. The server is still the authority:
// two staff refunding at once both pass here and one of them gets `refund_exceeds_balance`.
export function validateRefundAmount(raw: string, remaining: number, currency?: string): string | null {
  const trimmed = raw.trim();
  const exponent = currency ? currencyExponent(currency) : 3;
  const fraction = exponent ? `(?:\\.\\d{1,${exponent}})?` : "";
  if (!new RegExp(`^\\d+${fraction}$`).test(trimmed)) return t`Enter an amount with no more decimals than the currency has.`;
  const amount = Number(trimmed);
  if (amount <= 0) return t`Refund amount must be greater than zero.`;
  if (amount > remaining) return t`Refund amount cannot exceed the remaining balance.`;
  return null;
}

/** Mount with `key={payment.id}` so the form state resets per payment. */
export function PaymentRefundDialog({
  makerspaceId,
  payment,
  onClose,
  releaseDeposit = false,
}: {
  makerspaceId: number;
  payment: PaymentRow;
  onClose: () => void;
  releaseDeposit?: boolean;
}) {
  const queryClient = useQueryClient();
  const remaining = remainingRefundable(payment);
  const offline = payment.status === "paid_offline";
  const [amount, setAmount] = useState(remaining.toFixed(currencyExponent(payment.currency)));
  const [reason, setReason] = useState("");
  const receiptState = useRefundReceipt();
  const [validationError, setValidationError] = useState<string | null>(null);
  const mutation = useMutation({
    mutationFn: () => offline
      ? recordOfflineRefund(makerspaceId, payment.id, {
        amount: amount.trim(), reason: reason.trim(), receipt: receiptState.receipt(),
      }, releaseDeposit)
      : refundPayment(makerspaceId, payment.id, { amount: amount.trim(), reason: reason.trim() }),
    onSuccess: () => {
      invalidatePaymentViews(queryClient, makerspaceId);
      onClose();
    },
  });
  const submit = () => {
    if (mutation.isPending) return;
    const problem = validateRefundAmount(amount, remaining, payment.currency) ?? (offline ? receiptState.dateProblem() : null);
    setValidationError(problem);
    if (!problem) mutation.mutate();
  };
  const error = validationError ?? (mutation.error ? refundErrorMessage(mutation.error) : null);

  return (
    <FlowLayout presentation="dialog" open onCancel={() => { if (!mutation.isPending) onClose(); }} state={{ status: "ready" }}
      title={releaseDeposit ? t`Release deposit ${formatMoney(payment.amount, payment.currency)}` : t`Refund payment ${formatMoney(payment.amount, payment.currency)}`}
      steps={[{ key: "receipt", label: t`Refund details`, state: "current" }]} current="receipt"
      footer={{ next: { label: releaseDeposit ? t`Record deposit release` : t`Refund ${formatMoney(Number.isFinite(Number(amount)) ? amount || "0" : "0", payment.currency)}`,
        pending: mutation.isPending, pendingLabel: t`Recording refund…`, disabled: remaining <= 0,
        onClick: () => document.getElementById("payment-refund-form")?.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })) } }}
      work={<>
      <p className="text-sm text-muted">
        {t`${payment.subject_label} · refunded so far ${formatMoney(payment.refunded_amount, payment.currency)} · remaining ${formatMoney(remaining, payment.currency)}`}
      </p>
      <form
        id="payment-refund-form"
        className="mt-3 grid gap-3"
        onSubmit={(event) => {
          event.preventDefault();
          submit();
        }}
      >
        {offline ? (
          <>
            <p className="text-sm text-muted">{releaseDeposit ? t`After closing the loan, record the deposit money handed back to the borrower.` : t`Record money already returned.`} {t` This creates a permanent receipt.`}</p>
            <RefundReceiptFields state={receiptState} onEdit={() => setValidationError(null)} />
          </>
        ) : null}
        <Field label={t`Refund amount`} error={validationError ?? undefined}>
          <input
            className="desk-input"
            inputMode="decimal"
            value={amount}
            disabled={remaining <= 0}
            onChange={(event) => {
              setAmount(event.target.value);
              setValidationError(null);
            }}
          />
        </Field>
        <Field label={t`Reason (optional)`}>
          <input
            className="desk-input"
            maxLength={255}
            value={reason}
            onChange={(event) => setReason(event.target.value)}
          />
        </Field>
      </form>
      {error && !validationError ? (
        <p className="mt-3 text-sm text-danger" role="alert">{error}</p>
      ) : null}
      <RefundList refunds={payment.refunds} />
      </>}
    />
  );
}

function RefundList({ refunds }: { refunds: PaymentRow["refunds"] }) {
  if (!refunds?.length) return <div className="mt-4"><EmptyState message={t`No refunds recorded yet. Add the refund details above to record one.`} /></div>;
  const statusLabels = { pending: t`Pending`, succeeded: t`Succeeded`, failed: t`Failed` };
  return <section className="mt-4 grid gap-3" aria-label={t`Refunds`}>
    <h2 className="title-panel">{t`Refunds`}</h2>
    {refunds.map(refund => <ListRow key={refund.id} title={formatMoney(refund.amount, refund.currency)}
      meta={<>
        {refund.corrected ? t`Replaced receipt · ` : refund.amends ? t`Corrected receipt · ` : ""}
        <RelativeTime date={refund.created_at} />
        {refund.reason ? ` · ${refund.reason}` : ""}
        {refund.method ? ` · ${paymentMethodLabel(refund.method)}` : ""}
        {refund.reference ? ` · ${refund.reference}` : ""}
        {refund.refunded_at ? <span> {t` · Returned `}<RelativeTime date={refund.refunded_at} /></span> : null}
      </>}
      right={<StatusPill label={statusLabels[refund.status]}
        tone={refund.status === "succeeded" ? "success" : refund.status === "failed" ? "danger" : "warn"} />} />)}
  </section>;
}
