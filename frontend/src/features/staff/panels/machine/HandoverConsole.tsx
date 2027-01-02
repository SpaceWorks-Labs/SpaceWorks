import { Trans } from "@lingui/react/macro";
import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ListLayout } from "../../../../components/layouts";
import { ConfirmDialog, ListRow, OverflowMenu, PagePager, RelativeTime, StatusPill } from "../../../../components/ui";
import { toast } from "../../../../components/ui/toastStore";
import type { MachineServiceRequest } from "../../../../generated/api";
import { staffRequest } from "../../../../lib/api";
import type { Paginated } from "../../../../lib/usePaginatedQuery";
import { useStepBackPage } from "../../../../lib/useStepBackPage";
import { ChargeSettle } from "../../areaPayments/ChargeSettle";
import { useStaffGet } from "../shared";
import type { ServiceJobCounts } from "./ServiceConsoleSections";
import { useDebouncedValue } from "../../../../lib/useDebouncedValue";
import { HandoverCollectDialog } from "./HandoverCollectDialog";
import { isRetryable } from "../../../../lib/api/errors";
import { formatMoney } from "../../../../lib/money";

type Props = { makerspaceId: number; enabled: boolean };
/** `job_policy.UNCOLLECTED_AFTER_DAYS`: from day 14 a finished job may be marked Not collected. */
const UNCOLLECTED_AFTER_MS = 14 * 86_400_000;
const requester = (row: MachineServiceRequest) => row.requester_name || row.requester?.username || t`Unknown requester`;
const paymentInfo = (payment: MachineServiceRequest["payment"]) => {
  // A cancelled charge is not owed (paged-lists-r2 F2): no Unpaid pill, and ChargeSettle offers nothing.
  if (!payment || payment.status === "canceled") return null;
  const paid = ["paid_online", "paid_offline", "waived"].includes(payment.status ?? "");
  return { paid, label: payment.status === "waived" ? t`Waived` : (paid ? t`Paid ${ph({ paymentAmount: formatMoney(payment.amount, payment.currency) })}` : t`Unpaid ${ph({ paymentAmount: formatMoney(payment.amount, payment.currency) })}`) };
};

/** The API remains the authority for collection permission and makerspace scope. */
export function HandoverConsole({ makerspaceId, enabled }: Props) {
  const queryClient = useQueryClient();
  const [search, setSearch] = useState("");
  const [collecting, setCollecting] = useState<MachineServiceRequest | null>(null);
  const [uncollected, setUncollected] = useState<MachineServiceRequest | null>(null);
  const [page, setPage] = useState(1);
  const queryKey = ["machine-service-handover", makerspaceId];
  // Paged like every staff list (24 a page, decision 2096); the page is part of the key, and the
  // prefix `queryKey` still refreshes every page after a hand-over. The requester search and the Unpaid
  // count run on the server over every page (paged-lists-r1 F1).
  const term = useDebouncedValue(search.trim());
  const waiting = useStaffGet<Paginated<MachineServiceRequest> & { counts?: ServiceJobCounts; search_incomplete?: boolean }>([...queryKey, term, page],
    `/admin/makerspaces/${makerspaceId}/machine-service/requests?status=completed&counts=true${term ? `&q=${encodeURIComponent(term)}` : ""}&page=${page}`, enabled);
  const leaving = useStepBackPage(waiting, page, setPage);
  const searchFor = (value: string) => { setSearch(value); setPage(1); };
  // UX-B P2 stale lists: a hand-over or "not collected" also moves the job on the type's job board and list
  // console, and changes the Pickups count on the handover home (dashboard queue tiles).
  const changedLists = [queryKey, ["machine-job-board", makerspaceId], ["machine-service-requests", makerspaceId], ["dashboard", makerspaceId]];
  const refresh = () => { for (const key of changedLists) void queryClient.invalidateQueries({ queryKey: key }); };
  const markUncollected = useMutation({
    mutationFn: (id: number) => staffRequest(`/admin/machine-service/requests/${id}/uncollected`, { method: "POST", body: "{}" }),
    onSuccess: () => { setUncollected(null); toast(t`Marked not collected. The member has been told.`); refresh(); },
  });
  if (!enabled) return null;
  const rows = waiting.data?.results ?? [];
  const now = Date.now();
  // The live row, so a charge settled inside the dialog stops asking to be settled.
  const handing = collecting ? rows.find(row => row.id === collecting.id) ?? collecting : null;
  return <ListLayout standalone={false}
    header={{ title: t`Ready to collect`, subtitle: t`Finished jobs waiting for their owners.` }}
    state={{ status: waiting.isLoading || leaving ? "loading" : waiting.isError ? "error" : "ready", error: isRetryable(waiting.error) ? (t`Couldn't load finished jobs. Try again.`) : (waiting.error instanceof Error ? waiting.error.message : t`This content is no longer available for your access.`), onRetry: isRetryable(waiting.error) ? () => void waiting.refetch() : undefined }}
    stats={[{ label: t`Waiting`, value: waiting.data?.count ?? rows.length }, { label: t`Unpaid`, value: waiting.data?.counts?.unpaid ?? "—" }]}
    // paged-lists-r3 F1: the server could not check every job whose requester name matches, so say so above
    // the list (r4), where it shows even when the search leaves no rows.
    callout={waiting.data?.search_incomplete ? { size: "inline", tone: "warn", role: "status",
      lead: t`Too many jobs match this name to check them all, so some may be missing. Try the job number or the member's username.` } : undefined}
    filters={{ search: { label: t`Search by requester`, value: search, onChange: searchFor } }}
    isEmpty={!rows.length} empty={{ message: t`Nothing waiting. Finished jobs show up here for handover.` }}
    filteredEmpty={{ message: t`No jobs match this requester. Try another name.`, action: { label: t`Clear search`, onClick: () => searchFor("") } }}
    body={{ kind: "rows", rows: rows.map(row => {
      const payment = paymentInfo(row.payment);
      const late = row.completed_at ? now - Date.parse(row.completed_at) >= UNCOLLECTED_AFTER_MS : false;
      return <ListRow key={row.id} title={row.title}
        identity={{ kind: "avatar", name: requester(row), seed: String(row.requester?.id ?? requester(row)) }}
        meta={<span className="grid gap-2"><span>{requester(row)}{row.machine?.name ? ` · ${row.machine.name}` : ""}{row.completed_at ? <>{" · "}<Trans>finished <RelativeTime date={row.completed_at} inline exact /></Trans></> : null}</span>
          {payment ? <StatusPill label={payment.label} tone={payment.paid ? "success" : "warn"} /> : null}
          <ChargeSettle makerspaceId={makerspaceId} charge={row.payment} invalidateKeys={changedLists} /></span>}
        right={<span className="flex flex-wrap items-center gap-2">
          <button type="button" className="desk-button" onClick={() => setCollecting(row)}>{t`Hand over`}</button>
          {late ? <OverflowMenu label={t`More for ${ph({ title: row.title })}`} actions={[{ label: t`Mark not collected`, tone: "danger", onClick: () => setUncollected(row) }]} /> : null}
        </span>} />;
    }) }}
    detail={<>
      <PagePager page={page} setPage={setPage} count={waiting.data?.count} next={waiting.data?.next} disabled={waiting.isFetching} />
      {handing ? <HandoverCollectDialog job={handing} makerspaceId={makerspaceId} onClose={() => setCollecting(null)}
        onDone={() => { toast(t`Handed to ${ph({ requester: requester(handing) })}.`); setCollecting(null); refresh(); }} /> : null}
      <ConfirmDialog open={uncollected !== null} title={t`Mark not collected?`} tone="danger" confirmLabel={t`Mark not collected`}
        pending={markUncollected.isPending} error={markUncollected.error}
        message={t`The member did not pick this job up within 14 days. It leaves the pickup shelf and the member is told.`}
        onCancel={() => { setUncollected(null); markUncollected.reset(); }} onConfirm={() => { if (uncollected) markUncollected.mutate(uncollected.id); }} />
    </>}
  />;
}
