import { ph, t } from "@lingui/core/macro";
import { ListRow, RelativeTime, StatusPill } from "../../../components/ui";
import { formatMoney } from "../paymentsApi";
import { CASE_STATUS_LABELS, REASON_LABELS, caseTone, formatDuration, refundCaseCurrency, type RefundCase } from "./refundsApi";

/** One plain sentence explaining how the due figure was reached. */
export function policySentence(snapshot: unknown): string | null {
  if (!snapshot || typeof snapshot !== "object") return null;
  const difference = differenceSentence(snapshot as { shares?: unknown });
  if (difference) return difference;
  const value = policyFacts(snapshot as Record<string, unknown>);
  switch (value.rule) {
    case "event_cancelled_full": return t`The space cancelled the event, so the full amount is owed.`;
    case "staff_cancelled_full": return t`Staff cancelled this booking, so the full amount is owed.`;
    case "loan_not_collected_full": return t`The loan closed before pickup. Return the remaining deposit.`;
    case "no_policy": return t`No refund policy is set for this area. Decide the amount yourself.`;
    case "no_policy_area": return t`Refunds here have no automatic policy. Decide the amount yourself.`;
    case "nothing_left": return t`Nothing is left to refund on this charge.`;
    case "policy": {
      const percent = value.partial_percent;
      const feeAmount = value.fee_applied;
      // Ticket-order shares record the percentage since r2 F8; an older snapshot without it names the band only.
      const partial = percent != null ? `${percent}%` : t`part of the amount`;
      const band = value.band === "full" || value.band === "never_started" ? t`the full amount` : value.band === "partial"
        ? partial : value.band === "pro_rata" ? t`the unused part of the term` : t`nothing`;
      const fee = feeAmount != null && Number(feeAmount) > 0 ? t`, minus a ${feeAmount} cancellation fee` : "";
      if (value.area === "membership") {
        if (value.band === "never_started") return t`The renewal paid for a term that never started: the policy refunds the full amount${fee}.`;
        return t`Membership term cancelled: the policy refunds ${band}${fee}.`;
      }
      const minutes = Number(value.minutes_before_start ?? 0);
      const duration = formatDuration(minutes);
      return minutes > 0 ? t`Cancelled ${duration} before the start: the policy refunds ${band}${fee}.`
        : t`Cancelled after the start: the policy refunds ${band}${fee}.`;
    }
    default: return null;
  }
}

/**
 * F12: a share-based case (a ticket order, a pass: `{"shares": [facts, ...]}`) keeps its policy facts per
 * share, not at the top level. Without a top-level rule, the latest share explains the figure.
 */
function policyFacts(snapshot: Record<string, unknown>): Record<string, string | number | undefined> {
  const shares = Array.isArray(snapshot.shares) ? snapshot.shares : [];
  const last = shares[shares.length - 1];
  const facts = snapshot.rule === undefined && last && typeof last === "object" ? last : snapshot;
  return facts as Record<string, string | number | undefined>;
}

/** Lane L24: the shares a price drop, a cheaper prepaid job or a cancelled prepaid job added. */
function differenceSentence(snapshot: { shares?: unknown }): string | null {
  const shares = Array.isArray(snapshot.shares) ? snapshot.shares as { source?: string }[] : [];
  const sources = new Set(shares.map(share => share?.source));
  if (sources.has("price_drop")) return t`The price was lowered after this was paid. The amount is the difference.`;
  if (sources.has("quote_difference")) return t`The prepaid job cost less than its quote. The amount is the difference.`;
  if (sources.has("job_cancelled")) return t`The member cancelled this prepaid job before it started.`;
  return null;
}

export function PolicySnapshotLine({ snapshot }: { snapshot: unknown }) {
  const sentence = policySentence(snapshot);
  return sentence ? <p className="text-sm text-muted">{sentence}</p> : null;
}

export function RefundCaseRow({ row, onOpen }: { row: RefundCase; onOpen?: () => void }) {
  const money = (value: string) => formatMoney(value, refundCaseCurrency(row));
  const shown = row.approved_amount ?? (Number(row.due_amount) > 0 ? row.due_amount : null);
  return <ListRow title={`${row.payment.member_name || t`Member`} · ${row.payment.subject_label}`} onClick={onOpen}
    meta={<span className="flex flex-wrap items-center gap-x-3 gap-y-1">
      <span>{REASON_LABELS[row.reason_code]}</span>
      {row.needs_finance_approval && row.status === "open" ? <span>{t`Space Manager or finance approves`}</span> : null}
      <span>{t`Paid ${ph({ paymentAmount: formatMoney(row.payment.amount, row.payment.currency) })}`}</span>
      {row.refund?.status === "failed" ? <span className="text-danger">{t`Provider refused the last attempt`}</span> : null}
      <RelativeTime date={row.created_at} />
    </span>}
    right={<div className="grid justify-items-end gap-1 text-right">
      <span className="font-display text-lg tabular-nums text-ink">{shown ? money(shown) : t`Staff decide`}</span>
      <StatusPill label={CASE_STATUS_LABELS[row.status]} tone={caseTone(row.status)} />
    </div>} />;
}
