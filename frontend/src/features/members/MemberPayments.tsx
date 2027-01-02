import { formatDate } from "../../lib/format";
import { decimalToMinor, formatMinorMoney, minorToDecimal } from "../../lib/money";
import { ph, t } from "@lingui/core/macro";
import { EmptyState, ListRow, SegmentedControl, StatusPill } from "../../components/ui";
import type { MemberPayment as GeneratedMemberPayment } from "../../generated/api";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { memberRequest, StructuredApiError } from "../../lib/api";
import { PaymentDueBadge, dueOptions } from "../staff/PaymentDueBadge";
import { formatMoney, paymentStatusLabel, settlementMethodLabel } from "../staff/paymentsApi";
import { PaymentDocuments } from "../payments/PaymentDocuments";
import { MemberRefundControl } from "./MemberRefundRequest";
import { MemberPaymentOffline, type OfflineCollection } from "./MemberPaymentOffline";
import { requireUrl, safeExternalUrl } from "../../lib/urlSafety";
import { LiveStatus } from "../../components/ui/LiveStatus";

// Additive API field until the coordinator regenerates the OpenAPI client.
export type MemberPayment = Omit<GeneratedMemberPayment, "refunded_amount" | "refunds" | "subject_type" | "refund_case" | "refund_requestable" | "continue_in_app" | "not_payable_reason"> & {
  subject_type: GeneratedMemberPayment["subject_type"] | "membership_request" | "membership_term_start";
  // Optional so older fixtures and the archived read-only list need not carry them.
  refund_case?: GeneratedMemberPayment["refund_case"]; refund_requestable?: boolean;
  refunded_amount?: string | number; due_at?: string | null; due_date?: string | null; due_state?: string;
  // Lane L5: UPI QR and claim (with billing.offline_claims) and the provider's masked method label.
  offline_collection?: OfflineCollection; method_label?: string; continue_in_app?: boolean;
  // Why this open charge cannot be paid now (the registration was rejected); the server writes the text.
  not_payable_reason?: string; still_owed?: boolean;
  refunds: Array<GeneratedMemberPayment["refunds"][number] & {
    method?: string; reference?: string; refunded_at?: string | null;
  }>;
};

export function useMemberCheckout(makerspaceId: number, slug: string) {
  const client = useQueryClient();
  const [blockedWebPayments, setBlockedWebPayments] = useState<ReadonlySet<number>>(() => new Set());
  const checkout = useMutation({
    mutationFn: (id: number) => memberRequest<{ checkout_url: string }>(
      `/member/makerspaces/${makerspaceId}/payments/${id}/checkout`, { method: "POST" },
    ),
    onSuccess: ({ checkout_url }) => {
      void client.invalidateQueries({ queryKey: ["member"] });
      window.location.assign(requireUrl(safeExternalUrl(checkout_url), t`The checkout address is invalid.`));
    },
    onError: (error, id) => {
      if (error instanceof StructuredApiError && error.status === 409 && error.code === "payment_rail_conflict") {
        setBlockedWebPayments(previous => new Set([...previous, id]));
      }
      void client.invalidateQueries({ queryKey: ["member", slug, "payments"] });
    },
  });
  return { checkout, blockedWebPayments };
}

// An "I paid" note staff have not decided yet: paying online too would pay the debt twice.
const claimOpen = (payment: MemberPayment) =>
  ["submitted", "awaiting_confirmation"].includes(payment.offline_collection?.claim?.status ?? "");

// A pending donation is an unfinished gift, never a debt (payments audit B-7): neutral, not "Pending".
const unpaidGift = (payment: MemberPayment) => payment.subject_type === "donation" && payment.status === "pending";

// DEEP-UX-3: the member's own queue -- what is still to pay, what is settled, what was refunded.
// A charge with a reason not to pay it now (no place at the event) is not owed either, unless the
// server says its money is already on its way (an "I paid" note, a payment staff are checking).
const owes = (payment: MemberPayment) => payment.status === "pending" && !unpaidGift(payment)
  && (!payment.not_payable_reason || Boolean(payment.still_owed));
const STATUS_VIEWS: Record<string, (payment: MemberPayment) => boolean> = {
  "": () => true,
  to_pay: owes,
  paid: (payment) => payment.status === "paid_online" || payment.status === "paid_offline",
  refunds: (payment) => (payment.refunds ?? []).some((refund) => refund.status !== "failed") || Boolean(payment.refund_case),
};

/** Amount still owed, one line per currency (never summed across currencies). */
function owedSummary(payments: MemberPayment[]) {
  const totals = new Map<string, number>();
  for (const payment of payments.filter(owes)) {
    const { amount } = payment;
    if (typeof amount !== "string" && typeof amount !== "number") continue;
    const currency = (payment.currency ?? "").toUpperCase();
    const minor = decimalToMinor(String(amount).replace(/(\.\d*?)0+$/, "$1"), currency);
    if (minor !== null) totals.set(currency, (totals.get(currency) ?? 0) + minor);
  }
  return [...totals].map(([currency, total]) =>
    currency ? formatMinorMoney(total, currency) : minorToDecimal(total, currency)).join(" + ");
}

// One locale-formatted amount; a row without a currency keeps the bare number.
const money = (amount: string, currency?: string | null) => (currency ? formatMoney(amount, currency) : amount);

export function MemberPaymentRows({
  payments,
  checkoutPaymentId,
  onCheckout,
  makerspaceId,
  timeZone,
  refunds = false,
  offlineClaims = refunds,
  morePages = false,
  owedTotals,
}: {
  payments: MemberPayment[];
  checkoutPaymentId?: number;
  onCheckout: (paymentId: number) => void;
  makerspaceId?: number;
  timeZone?: string;
  /** Offer "Request refund" on paid charges. Off for archived spaces' read-only history. */
  refunds?: boolean;
  /** Show the UPI / "I paid" block. Archived spaces keep it: the server still takes claims there. */
  offlineClaims?: boolean;
  /** These rows are one page of several, so an unpaid charge may be on another page. */
  morePages?: boolean;
  /** The server's total of everything still owed here, across all pages (absent where it is not read). */
  owedTotals?: Record<string, string> | null;
}) {
  const [dueFilter, setDueFilter] = useState("");
  const [view, setView] = useState("");
  const count = (key: string) => payments.filter(STATUS_VIEWS[key]).length;
  // A page is not the ledger: with several pages only the server's sum is said (persona-fx-membership F9).
  const owed = owedTotals ? Object.entries(owedTotals).map(([currency, amount]) => money(amount, currency.toUpperCase())).join(" + ")
    : morePages ? "" : owedSummary(payments);
  const option = (value: string, label: string, numbered: string) => ({ value, label: morePages ? label : numbered });
  const shown = payments.filter(STATUS_VIEWS[view] ?? STATUS_VIEWS[""]).filter((payment) => !dueFilter || payment.due_state === dueFilter);
  return (
    <>
    {owed ? <LiveStatus className="mb-3 text-sm font-semibold text-ink">{t`You owe ${owed}.`}</LiveStatus> : null}
    <div className="mb-3">
      <SegmentedControl label={t`Show payments`} value={view} onChange={setView} options={[
        option("", t`All`, t`All (${ph({ count: count("") })})`), option("to_pay", t`To pay`, t`To pay (${ph({ count: count("to_pay") })})`),
        option("paid", t`Paid`, t`Paid (${ph({ count: count("paid") })})`), option("refunds", t`Refunds`, t`Refunds (${ph({ count: count("refunds") })})`)]} />
    </div>
    <label className="grid gap-1 text-xs text-muted sm:max-w-xs"><span>{t`Payment due dates`}</span>
      <select className="desk-input" value={dueFilter} onChange={(event) => setDueFilter(event.target.value)}>
        <option value="">{t`All due dates`}</option>{dueOptions().map(([key, label]) => <option key={key} value={key}>{label}</option>)}
      </select>
    </label>
    <ul className="mt-3 space-y-2 text-sm text-muted [&>li>div>:first-child]:basis-48">
      {shown.map((payment) => (
        <li key={payment.id}><ListRow title={payment.subject_label} right={<div className="grid justify-items-end gap-1 text-right"><span className="font-display text-lg tabular-nums text-ink">{money(payment.amount, payment.currency)}</span><StatusPill label={unpaidGift(payment) ? t`Gift not completed` : payment.status ? paymentStatusLabel(payment.status) : t`Unknown`} tone={["paid_online", "paid_offline"].includes(payment.status || "") ? "success" : payment.status === "pending" && !unpaidGift(payment) ? "warn" : "neutral"} /></div>} meta={<>
          {/* Facts wrap as chips on a phone; the one action gets its own full-width line
              below them instead of sitting mid-sentence between separators. */}
          <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <PaymentDueBadge payment={payment} />
            {/* No rail behind this charge: the space takes it in person. Offering a
                payment link here called an endpoint that could not succeed. */}
            {payment.not_payable_reason ? <span>{payment.not_payable_reason}</span> : payment.continue_in_app ? <span>{t`Finish paying in the app.`}</span>
              : payment.status !== "pending" ? null : claimOpen(payment) ? <span>{t`Being checked by the space`}</span>
                : !payment.checkout_url && !payment.online_payment_available ? <span>{t`Pay at the space`}</span> : null}
            {payment.settlement ? (
              <span>
                {t`Received ${ph({ receivedAt: formatDate(payment.settlement.received_at) })} by ${ph({ settlementMethodLabel: settlementMethodLabel(payment.settlement.method) })}`}
              </span>
            ) : null}
            {payment.method_label ? <span>{t`Paid with ${ph({ methodLabel: payment.method_label })}`}</span> : null}
            {/* Money sent back on this charge. Pending refunds are shown too, so a payer
                who was told a refund is on its way can see it is recorded. */}
            {(payment.refunds ?? []).filter((refund) => refund.status !== "failed").map((refund, index) => (
              <span key={index} className="break-words">
                {refund.status === "succeeded" ? t`Refunded` : t`Refund pending`}{" "}
                <span className="tabular-nums">
                  {money(refund.amount, refund.currency)}
                </span>
                {refund.reason ? ` (${refund.reason})` : null}
                {refund.method ? <> {t`by ${ph({ settlementMethodLabel: settlementMethodLabel(refund.method) })}`}</> : ""}
                {refund.reference ? ` · ${refund.reference}` : ""}
              </span>
            ))}
          </span>
          {payment.continue_in_app ? null : payment.checkout_url && payment.online_payment_available !== false ? (
            <span className="mt-3 flex"><a className="desk-button-brand w-full sm:w-auto" href={payment.checkout_url}>{t`Pay now`}</a></span>
          ) : payment.status === "pending" && payment.online_payment_available && !claimOpen(payment) ? (
            <span className="mt-3 flex">
              <button
                className="desk-button w-full sm:w-auto"
                disabled={checkoutPaymentId !== undefined}
                onClick={() => onCheckout(payment.id)}
                type="button"
              >
                {t`Pay online`}</button>
            </span>
          ) : null}
          {offlineClaims && makerspaceId !== undefined && payment.offline_collection
            ? <MemberPaymentOffline timeZone={timeZone} makerspaceId={makerspaceId} paymentId={payment.id} offline={payment.offline_collection} /> : null}
          {refunds && makerspaceId !== undefined ? <MemberRefundControl makerspaceId={makerspaceId} payment={payment} /> : null}
        </>} /></li>
      ))}
    </ul>
    {payments.length > 0 && !shown.length ? <EmptyState message={view === "to_pay" && !dueFilter ? morePages ? t`Nothing to pay on this page. Check your other pages too.` : t`Nothing to pay. You are all settled.` : t`No payments match these filters. Choose another view.`} /> : null}
    {makerspaceId ? <PaymentDocuments key={makerspaceId} makerspaceId={makerspaceId} audience="member" /> : null}
    </>
  );
}
