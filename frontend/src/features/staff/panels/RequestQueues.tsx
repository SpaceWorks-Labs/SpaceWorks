import { ph, t } from "@lingui/core/macro";
import { StaffLoanRenew } from "../StaffLoanRenew";
import { featureEnabled } from "../../../lib/features";
import { useContext, useEffect, useState } from "react";
import { StaffListContext } from "../StaffListContext";
import { HandoverWizard } from "../handover/HandoverWizard";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import type { ReactNode } from "react";
import { useLocation } from "react-router-dom";
import { ListLayout } from "../../../components/layouts";
import type { Action, CalloutProps } from "../../../components/ui";
import { RouteLink } from "../../../components/ui/RouteLink";
import { distinctQueues, effectiveOrdering, requestTabGuidance, requestTabHref, requestTabLabels, requestTabSorts, visibleRequestTabs, type RequestTab, type RequestView } from "./requestTabs";
import { REQUEST_FILTER_DEFAULTS, RequestQueueFilterControls, requestFilterChips } from "./RequestQueueFilters";
import { useRequestQueues } from "./useRequestQueues";
import { defaultDueDate, localDateTimeValue } from "./requestQueueDates";
import { staffRequest } from "../../../lib/api";
import { useDebouncedValue } from "../../../lib/useDebouncedValue";
import { useUrlListState } from "../../../lib/useUrlListState";
import { ListViewControls } from "../ListViewControls";
import { issueErrorMessage } from "../issueErrors";
import { isStaleLendingConflict } from "../lendingRefusals";
import { type Makerspace } from "./shared";
import { RequestList } from "./QueuesList";
import { actionInvalidationScope, invalidateRequestQueues } from "./QueuesInvalidation";
import {
  AssignIssueModal,
  RejectRequestModal,
  ReturnDueModal,
  ReturnRequestModal,
  type AssignIssueValues,
  type RejectRequestValues,
  type ReturnDueNotice,
  type ReturnDueValues,
  type ReturnRequestValues,
} from "./QueuesModals";
import { AcceptRequestModal } from "./QueuesAcceptModal";
import { DamageChargeDialog, needsDamageCharges } from "../loanCharges/DamageChargeStep";
import { RequestCancelDialog } from "./RequestCancelDialog";
import { BulkDecisionBar } from "../bulk/BulkDecisionBar";
import { BoxSpinner } from "../../../components/BoxSpinner";
import { isRetryable, StructuredApiError } from "../../../lib/api/errors";
import { useSendLoanReminder } from "./useSendLoanReminder";
export type RequestItem = {
  id: number;
  product_id: number;
  product_name: string;
  storage_location: string;
  tracking_mode: string;
  requires_asset_qr: boolean;
  requested_quantity: number;
  accepted_quantity: number;
  issued_quantity: number;
  returned_quantity: number;
  damaged_quantity: number;
  missing_quantity: number;
  needs_fix_quantity: number;
  issued_assets?: Array<{ asset_id: number; asset_tag: string; serial_number: string }>;
};
export type HardwareRequest = {
  id: number;
  /** Open item A26: the space and the borrower's account, for the borrower history drawer. */
  makerspace_id?: number;
  requester_id?: number;
  has_kit_checklist?: boolean;
  status: string;
  requester_username: string;
  requester_display?: string;
  requester_contact_email?: string;
  requester_contact_phone?: string;
  rejection_reason?: string;
  issue_evidence_id?: number | null;
  return_evidence_ids?: number[];
  requested_for: string;
  return_due_at: string | null;
  return_due_notice?: ReturnDueNotice | null;
  return_reminder_sent_at: string | null;
  created_at?: string;
  updated_at?: string;
  issued_at?: string | null;
  items: RequestItem[];
  // AdminRequestSerializer serializes the assigned container as the flat `assigned_box_label`.
  assigned_box_label?: string | null;
  assigned_box_id?: number | null;
  assigned_box?: { code: string; label: string };
  // Lane L12: the collection window; an accepted request expires after `pickup_until`.
  pickup_from?: string | null;
  pickup_until?: string | null;
};

export function Queues({ makerspace, guestOnly, canViewAudit = false, recovery, callout }: { makerspace: Makerspace; guestOnly: boolean; canViewAudit?: boolean; recovery?: ReactNode; callout?: CalloutProps }) {
  const queryClient = useQueryClient();
  // Tab counts reuse the dashboard numbers the shell already caches; no extra request is made.
  const counts = queryClient.getQueryData<{ pending_requests?: number; awaiting_issue?: number }>(["dashboard", makerspace.id]);
  const authority = useContext(StaffListContext);
  const can = (action: string) => authority.isSuperadmin || authority.actions?.includes(action);
  const canIssue = can("issue_request") && can("assign_box") && can("upload_evidence");
  const canReturn = can("return_request") && can("upload_evidence");
  const remind = useSendLoanReminder(makerspace.id, Boolean(can("return_request")));
  const [guided, setGuided] = useState<{ row: HardwareRequest; mode: "issue" | "return" } | null>(null);
  const [acceptRow, setAcceptRow] = useState<HardwareRequest | null>(null);
  const [dueRow, setDueRow] = useState<HardwareRequest | null>(null);
  const [rejectRow, setRejectRow] = useState<HardwareRequest | null>(null);
  const [assignIssueRow, setAssignIssueRow] = useState<HardwareRequest | null>(null);
  const [returnRow, setReturnRow] = useState<HardwareRequest | null>(null);
  const [chargeRequestId, setChargeRequestId] = useState<number | null>(null);
  const [cancelRow, setCancelRow] = useState<HardwareRequest | null>(null);
  const [modalError, setModalError] = useState("");
  const [defaultLoanDays, setDefaultLoanDays] = useState(String(makerspace.default_loan_days ?? 7));
  const location = useLocation();
  // DEEP-UX-1: an empty ordering means "this queue's own default" (due date first for loans, recently closed for history).
  const list = useUrlListState({ request: "", requestView: "overview", queue: "", id: "", search: "", ordering: "", pendingPage: "1", acceptedPage: "1", activePage: "1", overduePage: "1", historyPage: "1", history: "false", ...REQUEST_FILTER_DEFAULTS });
  const visible = visibleRequestTabs(guestOnly, authority.actions, authority.isSuperadmin);
  const search = list.values.search;
  const debouncedSearch = useDebouncedValue(search);
  const queues = useRequestQueues(makerspace.id, list.values, visible, debouncedSearch, list.setPage);
  const { tab, selected, queries, involved } = queues;
  const view: RequestView = tab ?? "pending";
  const chips = requestFilterChips(view, list.values, patch => list.update(patch));
  const clearFilters = () => list.update({ search: "", id: "", request: "", requestView: "overview", ...REQUEST_FILTER_DEFAULTS });
  const narrowed = Boolean(debouncedSearch || chips.length);
  // Badges only on the queues that wait on staff (review, hand over, chase), and only when non-zero.
  // The open queue's own count wins while nothing narrows it; otherwise the dashboard's numbers.
  const waiting = (key: RequestView) => key === "overdue" ? queues.overdueCount
    : key === tab && !narrowed ? selected.count
    : key === "pending" ? counts?.pending_requests : key === "accepted" ? counts?.awaiting_issue : undefined;
  const tabCount = (key: RequestView) => {
    const value = key === "pending" || key === "accepted" || key === "overdue" ? waiting(key) : undefined;
    return value ? value : undefined;
  };
  const sortValue = view === "all" ? (requestTabSorts.all.some(([value]) => value === list.values.ordering) ? list.values.ordering : "-created_at") : effectiveOrdering(view, list.values.ordering);
  const openGuided = (row: HardwareRequest, mode: "issue" | "return") => {
    // Close the detail before opening its task dialog, so focus stays in one overlay.
    list.update({ request: "", id: "", queue: tab ?? "", history: "false", requestView: "overview" }, false);
    setGuided({ row, mode });
  };

  const action = useMutation({
    mutationFn: ({ path, body }: { path: string; body?: object }) => staffRequest<HardwareRequest>(path, { method: "POST", body: JSON.stringify(body ?? {}) }),
    onSuccess: (data, { path }) => invalidateRequestQueues(queryClient, makerspace.id, actionInvalidationScope(path), data),
    // UI-EDIT-A: a stale view (the request already moved on) refreshes the queues so the row shows its real state.
    onError: (error, { path }) => { if (isStaleLendingConflict(error)) invalidateRequestQueues(queryClient, makerspace.id, actionInvalidationScope(path)); },
  });
  useEffect(() => {
    setDefaultLoanDays(String(makerspace.default_loan_days ?? 7));
  }, [makerspace.default_loan_days, makerspace.id]);

  const openModal = (setter: (row: HardwareRequest | null) => void, row: HardwareRequest) => {
    list.update({ request: "", id: "", queue: tab ?? "", history: "false", requestView: "overview" }, false);
    setModalError("");
    setter(row);
  };
  const closeModals = () => {
    if (action.isPending) return;
    setAcceptRow(null);
    setDueRow(null);
    setRejectRow(null);
    setAssignIssueRow(null);
    setReturnRow(null);
    setModalError("");
  };
  const runAction = async (path: string, body?: object, onDone: (data: unknown) => void = closeModals) => {
    setModalError("");
    try {
      onDone(await action.mutateAsync({ path, body }));
    } catch (error) {
      setModalError(issueErrorMessage(error, t`Action failed.`));
    }
  };
  const submitReturnDue = (values: ReturnDueValues) => {
    // Saved as entered; a closed-time warning keeps the dialog open so staff can adjust it.
    if (dueRow) void runAction(`/admin/requests/${dueRow.id}/return-due`, { return_due_at: values.returnDueAt ? new Date(values.returnDueAt).toISOString() : null }, (data) => {
      const saved = data as HardwareRequest | undefined;
      if (saved?.return_due_notice) setDueRow(saved);
      else closeModals();
    });
  };
  const submitAccept = (acceptedQuantities: { item_id: number; quantity: number }[]) => {
    if (acceptRow) void runAction(`/admin/requests/${acceptRow.id}/accept`, { accepted_quantities: acceptedQuantities });
  };
  const submitReject = (values: RejectRequestValues) => {
    if (rejectRow) void runAction(`/admin/requests/${rejectRow.id}/reject`, { reason: values.reason });
  };
  const submitReturn = (values: ReturnRequestValues) => {
    if (returnRow) void runAction(`/admin/requests/${returnRow.id}/return`, { evidence_id: values.evidenceId, box_code: values.boxCode, capture_source: values.captureSource, remark: values.remark, resolutions: values.resolutions, kit_checklist: values.kitChecklist ?? [] }, () => { closeModals(); if (needsDamageCharges(makerspace, values.resolutions)) setChargeRequestId(returnRow.id); });
  };
  const submitAssignIssue = async (values: AssignIssueValues) => {
    if (!assignIssueRow) return;
    setModalError("");
    let boxAssigned = false;
    try {
      const assigned = await action.mutateAsync({ path: `/admin/requests/${assignIssueRow.id}/assign-box`, body: { box_code: values.boxCode } }) as HardwareRequest;
      boxAssigned = true;
      await action.mutateAsync({
        path: `/admin/requests/${assignIssueRow.id}/issue`,
        body: { evidence_id: values.evidenceId, remark: values.remark, rejects: values.rejects,
          asset_qr_payloads: values.assetQrPayloads, kit_checklist: values.kitChecklist ?? [],
          expected_box_id: assigned?.assigned_box_id ?? undefined,
          issue_quantities: values.issueQuantities, short_reason: values.shortReason },
      });
      closeModals();
    } catch (error) {
      const message = (error instanceof StructuredApiError && error.code === "box_unavailable" && error.detail)
        || issueErrorMessage(error);
      setModalError(boxAssigned ? t`Box assigned, but issue failed: ${message} The request still needs the issue step; retry with the assigned box.` : message);
    }
  };

  const primary = (row: HardwareRequest, queue: RequestView | undefined = tab): Action | undefined => {
    if (queue === "pending" && can("accept_request")) return { label: t`Accept`, onClick: () => openModal(setAcceptRow, row), disabled: action.isPending };
    if (queue === "accepted" && canIssue) return { label: t`Start handover`, onClick: () => openGuided(row, "issue"), disabled: action.isPending };
    if ((queue === "active" || queue === "overdue") && canReturn) return { label: t`Record return`, onClick: () => openGuided(row, "return"), disabled: action.isPending };
  };
  // UI-EDIT-A: the due date can be set only once accepted (handover_workflow.set_return_due) and needs accept_request.
  const menu = (row: HardwareRequest, queue: RequestView | undefined = tab): Action[] => queue === "history" ? [] : [
    ...(queue !== "pending" && can("accept_request") ? [{ label: t`Set due`, onClick: () => openModal(setDueRow, row), disabled: action.isPending }] : []),
    ...(queue === "accepted" && canIssue ? [{ label: t`Assign + issue (quick form)`, onClick: () => openModal(setAssignIssueRow, row), disabled: action.isPending }] : []),
    ...((queue === "active" || queue === "overdue") && canReturn ? [{ label: t`Partial return (quick form)`, onClick: () => openModal(setReturnRow, row), disabled: action.isPending }] : []),
    ...(queue === "overdue" ? remind(row) : []),
    ...(queue === "overdue" && row.requester_contact_email ? [{ label: t`Email the borrower`, href: `mailto:${row.requester_contact_email}?subject=${encodeURIComponent(t`Overdue loan #${ph({ id: row.id })}`)}` }] : []),
    ...((queue === "pending" || queue === "accepted") && can("accept_request") ? [{ label: t`Cancel request`, tone: "danger" as const, confirms: true, onClick: () => openModal(setCancelRow, row) }] : []),
  ];
  const messages: Record<RequestView, string> = {
    all: t`No requests in any queue yet. New requests land in Pending review.`,
    pending: t`No requests waiting for review. Check Ready for handover for the next step.`,
    accepted: t`Nothing to hand over. Accepted requests land here.`,
    active: t`Nothing is out on loan. Check Ready for handover to issue a request.`,
    overdue: t`Nothing is overdue. Loans past their return date land here.`,
    history: t`Returned and closed requests will appear here. Check the other queues for work in progress.`,
  };
  const retry = () => { if (queues.probeError) queues.retry(); else { involved.forEach(key => { if (queries[key].isError) void queries[key].refetch(); }); queues.retryBadge(); } };
  const loadError = (queues.probeError ? visible : involved).map(key => queries[key].error).find(Boolean);
  const state = queues.finding || involved.some(key => queries[key].isLoading) ? { status: "loading" as const }
    : queues.probeError || involved.some(key => queries[key].isError) ? { status: "error" as const,
      error: isRetryable(loadError) ? (queues.probeError ? t`Couldn't open request #${ph({ id: list.values.id || list.values.request })}. Try again.` : t`Couldn't load requests. Try again.`) : loadError?.message,
      onRetry: isRetryable(loadError) ? retry : undefined }
    : { status: "ready" as const };
  return <div onClickCapture={event => {
    const anchor = (event.target as HTMLElement).closest('nav[aria-label="Page sections"] a');
    if (!anchor || anchor.closest('[role="dialog"]') || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    const next = new URL((anchor as HTMLAnchorElement).href).searchParams.get("queue");
    if (next && (next === "all" ? distinctQueues(visible).length > 1 : visible.includes(next as RequestTab))) {
      event.preventDefault();
      // Same canonical form as the link itself: queue-only filters and a sort the queue lacks are dropped.
      const target = new URL((anchor as HTMLAnchorElement).href).searchParams;
      list.update({ queue: next, history: "false", request: "", requestView: "overview", status: "", due: "", ordering: target.get("ordering") ?? "" });
    }
  }}>
    <ListLayout header={{ title: t`Requests`, subtitle: requestTabGuidance[view],
      meta: queues.finding ? <BoxSpinner label={t`Finding request #${ph({ id: list.values.id || list.values.request })}…`} /> : undefined,
      primary: tab === "accepted" && selected.count === 1 && selected.results[0] ? primary(selected.results[0]) : undefined }}
      callout={callout}
      tabs={[...visible, ...(distinctQueues(visible).length > 1 ? ["all" as const] : [])].map(key => ({ key, label: requestTabLabels[key], href: requestTabHref(location.pathname, location.search, key),
        count: tabCount(key) }))}
      activeTab={tab} state={state} isEmpty={!visible.length || queues.notFound || involved.every(key => !queries[key].results.length)}
      empty={{ message: !visible.length ? t`You don't have access to request queues in this makerspace.`
        : queues.notFound ? t`We couldn't find request #${ph({ id: list.values.id || list.values.request })} in your queues.` : messages[view] }}
      filtered={Boolean(search || list.values.id || list.values.request || chips.length)}
      filteredEmpty={{ message: queues.notFound ? t`We couldn't find request #${ph({ id: list.values.id || list.values.request })} in your queues.` : t`No requests match these filters. Clear filters to see your queue.`,
        action: { label: t`Clear filters`, onClick: clearFilters } }}
      filters={{ toolbar: <ListViewControls searchControl={{ label: t`Search requests`, placeholder: t`Search by name, email, phone or purpose`, value: search, onChange: value => list.setFilter("search", value) }}
        state={{ ...list, values: { ...list.values, ordering: sortValue } }} makerspaceId={makerspace.id} entity="requests" search={false} sorts={requestTabSorts[view]}
        controls={<RequestQueueFilterControls makerspaceId={makerspace.id} tab={view} values={list.values} update={patch => list.update(patch)}
          canSearchItems={Boolean(authority.isSuperadmin || authority.actions?.includes("view_inventory"))} />}
        activeCount={chips.length} chips={chips} onClear={clearFilters} /> }}
      body={{ kind: "rows", rows: <div role="region" aria-label={requestTabLabels[view]} className={tab === "all" ? "grid gap-8" : undefined}>
        {/* Decision 242 / U5: accept or reject many pending requests at once (all or nothing). */}
        {tab === "pending" && can("accept_request") && can("reject_request") ? <BulkDecisionBar title={t`Decide several borrow requests`}
          rows={queries.pending.results.map(row => ({ id: row.id, label: `#${row.id} · ${row.requester_display || row.requester_username} · ${row.items.map(item => `${item.product_name} × ${item.requested_quantity}`).join(", ")}` }))}
          decisions={[{ key: "accept", label: t`Accept in full` }, { key: "reject", label: t`Reject`, needsReason: true, danger: true }]}
          path={decision => `/admin/bulk/requests/${decision}`}
          onDone={() => { invalidateRequestQueues(queryClient, makerspace.id, actionInvalidationScope("/accept")); void queryClient.invalidateQueries({ queryKey: ["dashboard", makerspace.id] }); }} /> : null}
        {involved.map(key => {
          const rows = queries[key].results;
          if (tab === "all" && !rows.length) return null;
          const list = <RequestList makerspace={makerspace} rows={rows} canViewAudit={canViewAudit} primary={row => primary(row, key)} menu={row => menu(row, key)}
            reject={key === "pending" && can("reject_request") ? row => ({ label: t`Reject`, tone: "danger", onClick: () => openModal(setRejectRow, row), disabled: action.isPending }) : undefined}
            extra={(key === "active" || key === "overdue") && makerspace.enabled_features?.includes("loans.renewals") ? row => <StaffLoanRenew makerspaceId={makerspace.id} requestId={row.id} /> : undefined} />;
          return tab !== "all" ? <div key={key}>{list}</div> : <section key={key} aria-label={requestTabLabels[key]} className="grid gap-3">
            <h2 className="title-section">{requestTabLabels[key]} <span className="font-normal text-muted">({queries[key].count})</span></h2>
            {list}
            {queries[key].count > rows.length ? <RouteLink className="inline-flex min-h-11 w-fit items-center text-sm font-semibold text-accent-ink underline" href={requestTabHref(location.pathname, location.search, key)}>
              {t`Show all ${ph({ keyCount: queries[key].count })} in ${ph({ requestTabLabel: requestTabLabels[key] })}`}</RouteLink> : null}
          </section>;
        })}
      </div> }}
      pagination={visible.length && !queues.finding && tab !== "all" ? { page: selected.page, pageSize: selected.pageSize, count: selected.count, onChange: selected.setPage } : undefined}
      detail={<><div className="mt-8">{recovery}</div>
      <AcceptRequestModal row={acceptRow} open={Boolean(acceptRow)} pending={action.isPending} error={modalError} onClose={closeModals} onSubmit={submitAccept} />
      {guided ? <HandoverWizard key={`${makerspace.id}:${guided.row.id}:${guided.mode}`} row={guided.row} mode={guided.mode} makerspace={makerspace} canScanCards={Boolean(can("scan_member_cards"))} onClose={() => setGuided(null)} /> : null}
      <ReturnDueModal row={dueRow} defaultValue={dueRow?.return_due_at ? localDateTimeValue(dueRow.return_due_at) : localDateTimeValue(defaultDueDate(Number(defaultLoanDays) || 7).toISOString())} notice={dueRow?.return_due_notice} timeZone={makerspace.timezone} open={Boolean(dueRow)} pending={action.isPending} error={modalError} onClose={closeModals} onSubmit={submitReturnDue} />
      <RejectRequestModal row={rejectRow} open={Boolean(rejectRow)} pending={action.isPending} error={modalError} onClose={closeModals} onSubmit={submitReject} />
      <AssignIssueModal row={assignIssueRow} open={Boolean(assignIssueRow)} pending={action.isPending} error={modalError} onClose={closeModals} onSubmit={submitAssignIssue} makerspaceId={makerspace.id} kitEnabled={featureEnabled(makerspace.enabled_features ?? [], "loans.kit_checklist")} />
      <ReturnRequestModal row={returnRow} open={Boolean(returnRow)} pending={action.isPending} error={modalError} onClose={closeModals} onSubmit={submitReturn} makerspaceId={makerspace.id} />
      {cancelRow ? <RequestCancelDialog key={cancelRow.id} row={cancelRow} makerspaceId={makerspace.id} onClose={() => setCancelRow(null)} /> : null}
      {chargeRequestId ? <DamageChargeDialog key={chargeRequestId} makerspaceId={makerspace.id} requestId={chargeRequestId} onClose={() => setChargeRequestId(null)} /> : null}
      </>} />
  </div>;
}
