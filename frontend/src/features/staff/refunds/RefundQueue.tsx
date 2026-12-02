import { t } from "@lingui/core/macro";
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";

import { DetailLayout, ListLayout } from "../../../components/layouts";
import { CASE_STATUS_TABS, invalidateRefundViews, useRefundCases, type RefundCase } from "./refundsApi";
import { useQueueParams } from "../useQueueParams";
import { RefundCaseRow } from "./RefundCaseRow";
import { RefundDecisionDialog } from "./RefundDecisionDialog";
import { RefundPolicyPanel } from "./RefundPolicyPanel";
import { BulkDecisionBar } from "../bulk/BulkDecisionBar";
import { formatMoney } from "../paymentsApi";
import { isRetryable } from "../../../lib/api/errors";

const DECIDABLE = new Set(["open", "approval_failed"]);

/**
 * Refund cases the actor may read. The API narrows the list to their domains (or all of
 * them for finance); deciding re-checks authority per case, so `canDecide` only hides
 * buttons a finance-only reader could not use anyway.
 */
export function RefundQueue({ makerspaceId, makerspaceName, canDecide, canEditPolicy, enabledFeatures = [] }: {
  makerspaceId: number; makerspaceName?: string; canDecide: boolean; canEditPolicy: boolean; enabledFeatures?: readonly string[];
}) {
  // DEEP-UX-3: tab and page live in the URL (`refund_status`, `refund_page`), so a queue view is a stable link.
  const [queue, setQueue] = useQueueParams({ refund_status: "open", refund_page: "1" });
  const status = queue.refund_status === "all" ? "" : queue.refund_status;
  const page = Math.max(1, Number(queue.refund_page) || 1);
  const setPage = (next: number) => setQueue({ refund_page: String(next) });
  const [deciding, setDeciding] = useState<RefundCase | null>(null);
  const [policyOpen, setPolicyOpen] = useState(false);
  const queryClient = useQueryClient();
  const cases = useRefundCases(makerspaceId, { status, page });
  const tabs = CASE_STATUS_TABS.map(([value, label]) => ({
    key: value || "all", label, count: status === value ? cases.data?.count : undefined,
  }));
  return <ListLayout
    header={{ title: t`Refunds`, subtitle: makerspaceName ? t`What members may be owed by ${makerspaceName}. No money moves until someone approves it.` : t`What members may be owed by your makerspace. No money moves until someone approves it.`,
      secondary: { label: t`Refund policy`, onClick: () => setPolicyOpen(true) } }}
    state={cases.isLoading ? { status: "loading" } : cases.error && !cases.data
      ? { status: "error", error: isRetryable(cases.error) ? (t`Couldn't load refunds. Try again.`) : (cases.error instanceof Error ? cases.error.message : t`This content is no longer available for your access.`), onRetry: isRetryable(cases.error) ? () => { void cases.refetch(); } : undefined } : { status: "ready" }}
    isEmpty={cases.data?.count === 0}
    empty={{ message: status === "open" ? t`Nothing to decide. New refund requests and cancellations that owe money appear here.` : t`No refunds in this view yet.` }}
    tabs={tabs} activeTab={status || "all"} onTabChange={(key) => setQueue({ refund_status: key, refund_page: "1" })}
    pagination={{ page, count: cases.data?.count ?? 0, pageSize: 24, onChange: setPage }}
    body={{ kind: "rows", rows: <>
      {/* Decision 242 / U5: decide several open cases together; an offline-paid case needs its own receipt, so it stops the batch. */}
      {canDecide && status === "open" ? <BulkDecisionBar title={t`Decide several refunds`}
        rows={(cases.data?.results ?? []).filter(row => row.status === "open").map(row => ({ id: row.id, label: `${row.payment.member_name || t`Member`} · ${row.payment.subject_label} · ${formatMoney(row.due_amount, row.payment.currency)}` }))}
        decisions={[{ key: "approve", label: t`Approve refunds` }, { key: "decline", label: t`Decline`, needsReason: true, danger: true }]}
        path={decision => `/admin/makerspaces/${makerspaceId}/refund-cases/bulk/${decision}`}
        onDone={() => invalidateRefundViews(queryClient, makerspaceId)} /> : null}
      {(cases.data?.results ?? []).map((row) =>
        <RefundCaseRow key={row.id} row={row} onOpen={canDecide && DECIDABLE.has(row.status) ? () => setDeciding(row) : undefined} />)}</> }}
    detail={<>
      {deciding ? <RefundDecisionDialog key={deciding.id} makerspaceId={makerspaceId} refundCase={deciding}
        cancelTicketsAvailable={enabledFeatures.includes("events.refund_cancels_tickets")}
        onClose={() => setDeciding(null)} /> : null}
      {policyOpen ? <DetailLayout presentation="drawer" open onClose={() => setPolicyOpen(false)} title={t`Refund policy`}
        state={{ status: "ready" }} main={<RefundPolicyPanel makerspaceId={makerspaceId} canEdit={canEditPolicy} />} /> : null}
    </>}
  />;
}
