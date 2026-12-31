import { t } from "@lingui/core/macro";
import type { QueryClient } from "@tanstack/react-query";

import type { PaymentReconciliation } from "../../generated/api";
import { StructuredApiError, staffRequest } from "../../lib/api";
import { paymentMethodLabel } from "../../lib/money";

export const PAYMENT_SUBJECTS = [
  ["machine_service_request", t`Machine service`],
  ["booking", t`Booking`],
  ["event_registration", t`Event registration`],
  ["makerspace_membership", t`Membership dues`],
  // Every `Payment.SubjectType`: a renewal or loan charge filtered as "All subjects" only
  // could not be found on its own, and rendered with a raw enum label.
  ["membership_term", t`Membership renewal`],
  ["membership_request", t`Membership admission`],
  ["membership_term_start", t`Membership term`], // #184: a term staff opened
  ["loan_deposit", t`Loan deposit`],
  ["loan_late_fee", t`Late return fee`],
  ["loan_rental", t`Loan rental`],
  ["loan_damage", t`Loan damage charge`],
  ["loan_lost", t`Lost item charge`],
  ["machine_session", t`Machine session`],
  ["event_order", t`Event ticket order`],
  ["event_venue_fee", t`Event venue fee`],
  ["donation", t`Donation`],
  ["sponsorship", t`Sponsorship`],
  ["submission_fee", t`Project entry fee`],
  ["team_registration", t`Team registration`],
  ["event_deposit", t`Event deposit`],
  ["shop_order", t`Shop order`],
  ["guest_pass", t`Day pass`],
] as const;

export const PAYMENT_STATUSES = [
  ["pending", t`Pending`],
  ["paid_online", t`Paid online`],
  ["paid_offline", t`Paid offline`],
  ["waived", t`Waived`],
  ["canceled", t`Canceled`],
] as const;

// Mirrors `apps/payments/serializers_reconciliation.RefundSerializer`. A refund is a row
// per ATTEMPT: pending until the provider answers, then succeeded or failed. Pending rows
// still count against the refundable balance, which is why `remainingRefundable` below
// subtracts them and not only `refunded_amount` (succeeded only).
export type RefundRow = {
  id: number;
  amount: string;
  currency: string;
  status: "pending" | "succeeded" | "failed";
  reason: string;
  created_at: string;
  settled_at: string | null;
  provider?: "stripe" | "razorpay" | "manual";
  method?: string;
  reference?: string;
  refunded_at?: string | null;
  amends?: number | null;
  corrected?: boolean;
};

/** `refundable_balance`: the most a refund may be now, less what the bank took back in a lost dispute (B25-r9 O3). */
export type PaymentRow = Partial<Pick<PaymentReconciliation, "refundable_balance" | "lost_to_dispute" | "lost_in_other_currency">> & {
  id: number;
  subject_type: (typeof PAYMENT_SUBJECTS)[number][0];
  subject_id: number;
  subject_label: string;
  /** DEEP-UX-3: the payer (null for an account-less charge); the row links to their member 360. */
  member_id?: number | null;
  member_name?: string;
  status: (typeof PAYMENT_STATUSES)[number][0];
  due_at?: string | null;
  due_date?: string | null;
  due_state?: "" | "upcoming" | "due_today" | "overdue";
  amount: string;
  currency: string;
  refunded_amount: string;
  refunds: RefundRow[];
  // The standing manual receipt for a `paid_offline` charge, else null. Mirrors
  // `serializers_reconciliation.StaffSettlementSerializer`.
  settlement?: StaffSettlement | null;
  // Lane L5 row facts (method label, open claim/confirmation, flags, disputes, pay-link offer).
  ledger_flags?: { method_label: string; awaiting_confirmation_id: number | null; open_claim_id: number | null;
    open_flags: number; disputed: boolean; taxed: boolean; pay_link_available: boolean;
    // Still pending, but nobody can pay it any more. Optional until the API client is regenerated.
    not_collectable?: boolean };
  created_at: string;
  updated_at: string;
};

export type StaffSettlement = {
  id: number;
  method: string;
  reference: string;
  received_at: string;
  recorded_at: string;
  corrected: boolean;
};

/** DEEP-UX-3: `member` (a payer's user id, from the member 360) and `q` (payer or charge search) narrow the list. */
/** `refunded: "true"` (UX-PRO-FIX-2) keeps charges with a succeeded refund. */
export type PaymentPersonFilter = { member?: string; q?: string; refunded?: string; /** One charge, from a `?payment=` link. */ id?: string };

export function paymentListKey(makerspaceId: number, status: string, subject: string, forRecording = false, dueState = "", person: PaymentPersonFilter = {}) {
  return ["payments", makerspaceId, status, subject, forRecording, dueState, person.member ?? "", person.q ?? "", person.refunded ?? "", person.id ?? ""] as const;
}

export function paymentListPath(makerspaceId: number, status: string, subject: string, forRecording = false, dueState = "", person: PaymentPersonFilter = {}) {
  const query = new URLSearchParams();
  if (forRecording) query.set("for_recording", "true");
  if (status) query.set("status", status);
  if (subject) query.set("subject_type", subject);
  if (dueState) query.set("due_state", dueState);
  if (person.member) query.set("member", person.member);
  if (person.q) query.set("q", person.q);
  if (person.refunded) query.set("refunded", person.refunded);
  if (person.id) query.set("id", person.id);
  const suffix = query.toString();
  return `/admin/makerspace/${makerspaceId}/payments${suffix ? `?${suffix}` : ""}`;
}

export const SETTLEMENT_METHODS = [
  ["cash", t`Cash`],
  ["upi", "UPI"],
  ["bank_transfer", t`Bank transfer`],
  ["card_machine", t`Card machine`],
  ["cheque", t`Cheque`],
  ["other", t`Other`],
] as const;

export type Settlement = { method: string; reference: string; received_at: string };

export function reconcilePayment(
  makerspaceId: number,
  action: "mark-offline" | "waive",
  ids: number[],
  bulk: boolean,
  settlement?: Settlement,
) {
  const base = `/admin/makerspace/${makerspaceId}/payments`;
  const path = bulk ? `${base}/bulk/${action}` : `${base}/${ids[0]}/${action}`;
  // Marking paid offline REQUIRES the receipt -- how and when the money arrived -- and
  // the API refuses without it. Waiving carries none, because no money moved.
  const body =
    action === "mark-offline"
      ? { ...(bulk ? { ids } : {}), settlement }
      : bulk
        ? { ids }
        : undefined;
  return staffRequest<PaymentRow | PaymentRow[]>(path, {
    method: "POST",
    ...(body ? { body: JSON.stringify(body) } : {}),
  });
}

/** Replace the receipt on an offline-settled charge. The old one stays in the ledger. */
export function amendSettlement(makerspaceId: number, paymentId: number, settlement: Settlement) {
  return staffRequest<PaymentRow>(
    `/admin/makerspace/${makerspaceId}/payments/${paymentId}/amend-settlement`,
    { method: "POST", body: JSON.stringify({ settlement }) },
  );
}

/** The translated label for a `Payment.Status` value ("none" when a subject has no charge). */
export function paymentStatusLabel(status: string) {
  if (status === "none") return t`No charge`;
  return PAYMENT_STATUSES.find(([key]) => key === status)?.[1] ?? status.replace(/_/g, " ");
}

export function paymentSubjectLabel(subject: string) {
  return PAYMENT_SUBJECTS.find(([key]) => key === subject)?.[1] ?? subject.replace(/_/g, " ");
}

export function settlementMethodLabel(method: string) {
  return SETTLEMENT_METHODS.find(([key]) => key === method)?.[1] ?? paymentMethodLabel(method);
}

export function settlementLabel(settlement: StaffSettlement) {
  const method = settlementMethodLabel(settlement.method);
  return settlement.reference ? `${method} · ${settlement.reference}` : method;
}

export function invalidatePaymentViews(queryClient: QueryClient, makerspaceId: number) {
  for (const key of ["finance-summary", "finance-entries", "paid-claims", "settlement-confirmations", "capture-flags", "finance-accounting"]) {
    void queryClient.invalidateQueries({ queryKey: [key, makerspaceId] });
  }
  void queryClient.invalidateQueries({ queryKey: ["payment-documents", "staff", makerspaceId] });
  for (const key of ["payments-ledger", "revenue-over-time", "cash-book", "accounting-journal", "payment-cash-book"]) {
    queryClient.invalidateQueries({ queryKey: ["operations-report", key] });
  }
  queryClient.invalidateQueries({ queryKey: ["payments", makerspaceId] });
  queryClient.invalidateQueries({ queryKey: ["operations-report", "payment-reconciliation"] });
  queryClient.invalidateQueries({ queryKey: ["dashboard", makerspaceId] });

}

export function refundPayment(
  makerspaceId: number,
  paymentId: number,
  body: { amount: string; reason: string; seat_ids?: number[] },
  idempotencyKey: string,
) {
  return staffRequest<PaymentRow>(`/admin/makerspace/${makerspaceId}/payments/${paymentId}/refund`, {
    method: "POST",
    headers: { "Idempotency-Key": idempotencyKey },
    body: JSON.stringify(body),
  });
}

export type RefundReceipt = { method: string; reference: string; refunded_at: string };

export function recordOfflineRefund(
  makerspaceId: number, paymentId: number,
  body: { amount: string; reason: string; receipt: RefundReceipt; seat_ids?: number[] }, releaseDeposit: boolean, idempotencyKey: string,
) {
  return staffRequest<PaymentRow>(`/admin/makerspace/${makerspaceId}/payments/${paymentId}/${releaseDeposit ? "release-deposit" : "refund-offline"}`, {
    method: "POST", headers: { "Idempotency-Key": idempotencyKey }, repeatIsError: true, body: JSON.stringify(body),
  });
}

export function amendRefund(makerspaceId: number, paymentId: number, refundId: number, receipt: RefundReceipt) {
  return staffRequest<PaymentRow>(`/admin/makerspace/${makerspaceId}/payments/${paymentId}/refunds/${refundId}/amend`, {
    method: "POST", body: JSON.stringify({ receipt }),
  });
}

/** Amount still refundable: what the server says, or without it the payment minus every pending or succeeded refund. */
export function remainingRefundable(row: Pick<PaymentRow, "amount" | "refunds" | "refundable_balance">) {
  if (row.refundable_balance != null) return Number(row.refundable_balance);
  const counted = (row.refunds ?? [])
    .filter((refund) => refund.status !== "failed" && !refund.corrected)
    .reduce((total, refund) => total + Number(refund.amount), 0);
  return Math.max(0, Math.round((Number(row.amount) - counted) * 1000) / 1000);
}

// One readable sentence per backend code (`services_refunds.RefundNotAllowed` and
// `RefundProviderFailure`); anything else falls back to the API's own detail text.
const REFUND_ERRORS = (): Record<string, string> => ({
  deposit_not_returned: t`Close the loan through its return workflow before recording a deposit release.`,
  refund_not_online: t`Only payments settled online can be refunded through the provider. Use Record refund for an offline payment.`,
  refund_not_offline: t`Only payments settled offline can have an offline refund recorded.`,
  refund_exceeds_balance: t`That amount is more than the remaining refundable balance of this payment.`,
  refund_amount_invalid: t`Enter a refund amount greater than zero, with no more decimals than the currency has.`,
  refund_place_required: t`Choose which place this money is for, then try again.`,
  refund_provider_failed: t`The payment provider rejected the refund. No money was sent back; the failed attempt is recorded on the payment.`,
});

export function refundErrorMessage(error: unknown) {
  if (error instanceof StructuredApiError && error.code && REFUND_ERRORS()[error.code]) {
    return REFUND_ERRORS()[error.code];
  }
  return error instanceof Error ? error.message : t`Refund failed.`;
}

export { formatMoney } from "../../lib/money";
