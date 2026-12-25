import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";

import { DetailLayout, ListLayout } from "../../../components/layouts";
import { CASE_STATUS_TABS, invalidateRefundViews, useRefundCases, refundCaseCurrency, type RefundCase } from "./refundsApi";
import { useQueueParams } from "../useQueueParams";
import { RefundCaseRow } from "./RefundCaseRow";
import { RefundDecisionDialog } from "./RefundDecisionDialog";
import { RefundPolicyPanel } from "./RefundPolicyPanel";
import { RefundBulkMatching } from "./RefundBulkMatching";
import { PriceDropOpenItems } from "./PriceDropOpenItems";
import { BulkDecisionBar } from "../bulk/BulkDecisionBar";
import { formatMoney } from "../paymentsApi";
import { currencyExponent } from "../../../lib/money";
import { isRetryable } from "../../../lib/api/errors";

const DECIDABLE = new Set(["open", "approval_failed"]);
const affectsMembership = (row: RefundCase) => row.area === "membership" && row.reason_code !== "price_drop";

function approvalSummary(rows: RefundCase[]) {
  const totals = new Map<string, number>();
  for (const row of rows) {
    const currency = refundCaseCurrency(row).toUpperCase();
    const scale = 10 ** currencyExponent(currency);
    const amount = Math.min(Number(row.due_amount), Number(row.refundable_balance));
    totals.set(currency, (totals.get(currency) ?? 0) + Math.round(amount * scale));
  }
  const amounts = [...totals].map(([currency, minor]) =>
    `${currency} ${formatMoney(minor / 10 ** currencyExponent(currency), currency)}`).join(", ");
  return t`Approve ${ph({ rowsCount: rows.length })} refunds totaling up to ${amounts}? The money goes back through the payment providers.`;
}

/**
 * Refund cases the actor may read. The API narrows the list to their domains (or all of
 * them for finance); deciding re-checks authority per case, so `canDecide` only hides
 * buttons a finance-only reader could not use anyway.
 */
export function RefundQueue({ makerspaceId, makerspaceName, canDecide, canEditPolicy, enabledFeatures = [] }: {
  makerspaceId: number; makerspaceName?: string; canDecide: boolean; canEditPolicy: boolean; enabledFeatures?: readonly string[];
}) {
  // DEEP-UX-3: tab and page live in the URL (`refund_status`, `refund_page`), so a queue view is a stable link.
  // F10: `refund_event` narrows the queue to one event's cases (the event drawer links here).
  const [queue, setQueue] = useQueueParams({ refund_status: "open", refund_page: "1", refund_event: "" });
  const eventId = Number(queue.refund_event) > 0 ? Number(queue.refund_event) : undefined;
  const status = queue.refund_status === "all" ? "" : queue.refund_status;
  const page = Math.max(1, Number(queue.refund_page) || 1);
  const setPage = (next: number) => setQueue({ refund_page: String(next) });
  const [deciding, setDeciding] = useState<RefundCase | null>(null);
  const [policyOpen, setPolicyOpen] = useState(false);
  const queryClient = useQueryClient();
  const cases = useRefundCases(makerspaceId, { status, page, eventId });
  const pageRows = cases.data?.results.length ?? 0;
  const matching = cases.data?.count ?? 0;
  const bulkKeepsMembership = cases.data?.bulk_keep_membership === true;
  const openCases = (cases.data?.results ?? []).filter(row => row.status === "open");
  const selectedCases = (ids: number[]) => openCases.filter(row => ids.includes(row.id));
  const tabs = CASE_STATUS_TABS.map(([value, label]) => ({
    key: value || "all", label, count: status === value ? cases.data?.count : undefined,
  }));
  return <><PriceDropOpenItems makerspaceId={makerspaceId} canSettle={canDecide} /><ListLayout
    header={{ title: t`Refunds`, subtitle: makerspaceName ? t`What members may be owed by ${makerspaceName}. No money moves until someone approves it.` : t`What members may be owed by your makerspace. No money moves until someone approves it.`,
      secondary: { label: t`Refund policy`, onClick: () => setPolicyOpen(true) } }}
    state={cases.isLoading ? { status: "loading" } : cases.error && !cases.data
      ? { status: "error", error: isRetryable(cases.error) ? (t`Couldn't load refunds. Try again.`) : (cases.error instanceof Error ? cases.error.message : t`This content is no longer available for your access.`), onRetry: isRetryable(cases.error) ? () => { void cases.refetch(); } : undefined } : { status: "ready" }}
    isEmpty={cases.data?.count === 0}
    empty={eventId ? { message: t`No refunds for this event in this view.`,
      action: { label: t`Show all refunds`, onClick: () => setQueue({ refund_event: "", refund_page: "1" }) } }
      : { message: status === "open" ? t`Nothing to decide. New refund requests and cancellations that owe money appear here.` : t`No refunds in this view yet.` }}
    tabs={tabs} activeTab={status || "all"} onTabChange={(key) => setQueue({ refund_status: key, refund_page: "1" })}
    pagination={{ page, count: cases.data?.count ?? 0, pageSize: 24, onChange: setPage, query: cases }}
    body={{ kind: "rows", rows: <>
      {eventId ? <p className="mb-3 flex flex-wrap items-center gap-2 text-sm text-muted">{t`Showing the refunds for one event.`}
        <button type="button" className="desk-button min-h-11" onClick={() => setQueue({ refund_event: "", refund_page: "1" })}>{t`Show all refunds`}</button></p> : null}
      {canDecide && status === "open" && matching >= 2 && (eventId || matching > pageRows) ? <RefundBulkMatching
        makerspaceId={makerspaceId} eventId={eventId} count={matching} onDone={() => invalidateRefundViews(queryClient, makerspaceId)} /> : null}
      {/* Decision 242 / U5: decide several open cases together; an offline-paid case needs its own receipt, so it stops the batch. */}
      {canDecide && status === "open" ? <BulkDecisionBar title={t`Decide several refunds`}
        rows={openCases.map(row => ({ id: row.id, label: `${row.payment.member_name || t`Member`} · ${row.payment.subject_label} · ${formatMoney(row.due_amount, refundCaseCurrency(row))}` }))}
        decisions={[{ key: "approve", label: t`Approve refunds`,
          canSubmit: ids => selectedCases(ids).every(row => row.payment.status !== "paid_offline" && Number(row.due_amount) > 0 && Number(row.refundable_balance) > 0
            && (bulkKeepsMembership || !affectsMembership(row))),
          confirmMembership: ids => bulkKeepsMembership && selectedCases(ids).some(affectsMembership),
          confirmMessage: ids => approvalSummary(selectedCases(ids)) },
        { key: "decline", label: t`Decline`, needsReason: true, danger: true }]}
        path={decision => `/admin/makerspaces/${makerspaceId}/refund-cases/bulk/${decision}`}
        onDone={() => invalidateRefundViews(queryClient, makerspaceId)} /> : null}
      {canDecide && status === "open" && openCases.length >= 2 ? <p className="text-sm text-muted">
        {bulkKeepsMembership ? t`Approve refunds individually when you need to enter an amount or record a receipt.`
          : t`Approve refunds individually when you need to choose whether to keep a membership, enter an amount, or record a receipt.`}
      </p> : null}
      {(cases.data?.results ?? []).map((row) =>
        <RefundCaseRow key={row.id} row={row} onOpen={canDecide && DECIDABLE.has(row.status) ? () => setDeciding(row) : undefined} />)}</> }}
    detail={<>
      {deciding ? <RefundDecisionDialog key={deciding.id} makerspaceId={makerspaceId} refundCase={deciding}
        cancelTicketsAvailable={enabledFeatures.includes("events.refund_cancels_tickets")}
        onClose={() => setDeciding(null)} /> : null}
      {policyOpen ? <DetailLayout presentation="drawer" open onClose={() => setPolicyOpen(false)} title={t`Refund policy`}
        state={{ status: "ready" }} main={<RefundPolicyPanel makerspaceId={makerspaceId} canEdit={canEditPolicy} />} /> : null}
    </>}
  /></>;
}
