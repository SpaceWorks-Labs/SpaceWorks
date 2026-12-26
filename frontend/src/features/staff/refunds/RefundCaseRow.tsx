import { ph, t } from "@lingui/core/macro";
import { ListRow, RelativeTime, StatusPill } from "../../../components/ui";
import { formatMoney } from "../paymentsApi";
import { CASE_STATUS_LABELS, REASON_LABELS, caseTone, formatDuration, refundCaseCurrency, type RefundCase } from "./refundsApi";

function refundedPart(value: Record<string, string | number | undefined>): string {
  switch (value.band) {
    case "full": case "never_started": return t`The policy refunds the full amount.`;
    // Ticket-order shares record the percentage since r2 F8; an older snapshot without it names the band only.
    case "partial": return value.partial_percent != null ? t`The policy refunds ${ph({ percent: value.partial_percent })}% of the amount.` : t`The policy refunds part of the amount.`;
    case "pro_rata": return t`The policy refunds the unused part of the term.`;
    default: return t`The policy refunds nothing.`;
  }
}

const LOWERS_PRICE = new Set(["price_drop", "quote_difference"]);

/** Plain sentences explaining how the due figure was reached. */
export function policySentence(snapshot: unknown): string | null {
  if (!snapshot || typeof snapshot !== "object") return null;
  const shares = (snapshot as { shares?: unknown }).shares;
  if (Array.isArray(shares) && shares.some(share => (share as { payment_time_unknown?: boolean })?.payment_time_unknown)) {
    return t`We do not know when this was paid. It may have been before the deadline. Check before you refund.`;
  }
  const rest = Array.isArray(shares) ? shares.filter(share => !LOWERS_PRICE.has((share as { source?: string })?.source ?? "")) : [];
  if (Array.isArray(shares) && rest.length > 0 && rest.length < shares.length) {
    const cancelled = policySentence({ ...snapshot, shares: rest });
    return [t`Part of the amount is a price that was lowered after this was paid.`, cancelled].filter(Boolean).join(" ");
  }
  const difference = differenceSentence(snapshot as { shares?: unknown });
  if (difference) return difference;
  const value = policyFacts(snapshot as Record<string, unknown>);
  switch (value.rule) {
    case "event_cancelled_full": return t`The space cancelled the event, so the full amount is owed.`;
    case "staff_cancelled_full": return t`Staff cancelled this booking, so the full amount is owed.`;
    case "loan_not_collected_full": return t`The loan closed before pickup. Return the remaining deposit.`;
    case "space_ended_no_policy": return t`Staff took this place away and no refund policy is set, so the full remaining amount is offered. You decide.`;
    case "no_policy": return t`No refund policy is set for this area. Decide the amount yourself.`;
    case "no_policy_area": return t`Refunds here have no automatic policy. Decide the amount yourself.`;
    case "nothing_left": return t`Nothing is left to refund on this charge.`;
    case "policy": {
      // Whole sentences, never a phrase dropped into another: each one can be translated on its own.
      const minutes = Number(value.minutes_before_start ?? 0);
      const when = value.area === "membership"
        ? value.band === "never_started" ? t`The renewal paid for a term that never started.` : t`Membership term cancelled.`
        : minutes > 0 ? t`Cancelled ${ph({ duration: formatDuration(minutes) })} before the start.` : t`Cancelled after the start.`;
      const feeAmount = value.fee_applied;
      const fee = feeAmount != null && Number(feeAmount) > 0 ? t`A cancellation fee of ${feeAmount} is taken off.` : "";
      return [when, refundedPart(value), fee].filter(Boolean).join(" ");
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

/** B25-r9 O5: part of this order's money went back without a ticket named, so this person may have had it already. */
function unplacedMoney(snapshot: unknown): string | null {
  const shares = (snapshot as { shares?: unknown } | null)?.shares;
  const found = (Array.isArray(shares) ? shares as { unplaced?: string }[] : []).filter(share => Number(share?.unplaced) > 0);
  return found[found.length - 1]?.unplaced ?? null;
}

export function PolicySnapshotLine({ snapshot, currency }: { snapshot: unknown; currency?: string }) {
  const sentence = policySentence(snapshot);
  const unplaced = currency ? unplacedMoney(snapshot) : null;
  return <>
    {sentence ? <p className="text-sm text-muted">{sentence}</p> : null}
    {unplaced && currency ? <p className="text-sm text-ink">{t`${ph({ unplaced: formatMoney(unplaced, currency) })} of this order already went back without saying for which ticket. Check that it was not for this one before you approve.`}</p> : null}
  </>;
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
