import { useEventDateTime } from "../../events/EventTimeInput";
import { ph, t } from "@lingui/core/macro";
import { formatMinorMoney } from "../../../lib/money";
import { reimbursementStateLabel } from "../../events/reimbursements/labels";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { ListLayout } from "../../../components/layouts";
import { StatusBadge } from "../../../components/ui";
import type { EventScope } from "../../events/stagedForms/privateQueries";
import { useClaimQueue } from "./api";
import { CLAIM_QUEUES, claimQueueEmpty, claimQueueLabel, isQueue, queueCount, statesOf, type ClaimQueue } from "./reimbursementQueues";
import { isRetryable } from "../../../lib/api/errors";

const REVIEWABLE = ["submitted", "under_review"];

/** Expense claims by queue (`?claimQueue=`): To review first, then waiting on the claimant, decided and closed. */
export function ReimbursementClaims({ scope, onOpen }: { scope: EventScope; onOpen: (id: number) => void }) {
  const dateTime = useEventDateTime();
  const [params, setParams] = useSearchParams();
  const queue: ClaimQueue = isQueue(CLAIM_QUEUES, params.get("claimQueue")) ? params.get("claimQueue") as ClaimQueue : "to_review";
  const [page, setPage] = useState(1);
  const query = useClaimQueue(scope, page, statesOf(CLAIM_QUEUES, queue));
  const counts = query.data?.state_counts;
  const changeQueue = (next: string) => { setPage(1); setParams(previous => { const values = new URLSearchParams(previous); values.set("claimQueue", next); return values; }); };
  return <ListLayout header={{ title: t`Expense claims`, subtitle: t`Screen claims or open the authorized finance decision view.` }}
    tabs={CLAIM_QUEUES.map(row => ({ key: row.key, label: claimQueueLabel(row.key), count: queueCount(CLAIM_QUEUES, counts, row.key) }))}
    activeTab={queue} onTabChange={changeQueue}
    state={{ status: query.isPending ? "loading" : query.error ? "error" : "ready", error: isRetryable(query.error) ? (t`Claims could not be loaded.`) : (query.error instanceof Error ? query.error.message : t`This content is no longer available for your access.`), onRetry: isRetryable(query.error) ? () => void query.refetch() : undefined }}
    isEmpty={query.data?.count === 0} empty={{ message: claimQueueEmpty(queue) }} pagination={{ page, pageSize: 24, count: query.data?.count ?? 0, onChange: setPage, query }}
    body={{ kind: "rows", rows: query.data?.results.map(row => <article key={row.id} className="grid gap-3 rounded-2xl border border-line bg-panel p-5">
      <div className="flex flex-wrap items-center justify-between gap-3"><h2 className="title-section">{row.owner_label}</h2>
        <StatusBadge status={row.state} label={reimbursementStateLabel(row.state)} /></div>
      <p>{t`Claimed ${ph({ claimedMinor: formatMinorMoney(row.claimed_minor, row.currency) })}`}</p><p className="text-sm text-muted">{t`Due ${ph({ dueAt: dateTime(row.due_at) })}`}</p>
      <button type="button" className={`${REVIEWABLE.includes(row.state) ? "desk-button-primary" : "desk-button"} justify-self-start`} onClick={() => onOpen(row.id)}>
        {REVIEWABLE.includes(row.state) ? t`Review claim` : t`View claim`}</button></article>) }} />;
}
