import { formatDate, formatDateTime } from "../../../lib/format";
import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { EmptyState, ErrorBlock, Field, ListRow, Modal, Pagination, StatusPill } from "../../../components/ui";
import { LogoLoader } from "../../../components/LogoLoader";
import { StructuredApiError } from "../../../lib/api";
import { lifecycleApi, lifecycleKeys, type ErasureBlocker, type ErasureRow } from "../membershipLifecycleApi";
import { Panel } from "../panels/shared";
import { BoxArt } from "../../../components/BoxSpinner";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { useStepBackPage } from "../../../lib/useStepBackPage";

function erasureStatusLabel(status: string) {
  return status === "approved" ? t`Approved` : status === "rejected" ? t`Rejected` : status === "requested" ? t`Requested` : t`Closed`;
}
/** The account-deletion codes, in the words of the staff member who has to close them. */
function blockerLabel(code: string) {
  const labels: Record<string, string> = {
    active_loans: t`Tools or hardware not returned`, unpaid_charges: t`Unpaid charges`, refund_in_progress: t`Refunds being paid out`,
    refund_under_review: t`Refunds waiting for a decision`, deposit_held: t`Deposits not returned`, open_requests: t`Open hardware requests`,
    problem_report_open: t`Open problem reports`, upcoming_bookings: t`Upcoming bookings`,
    upcoming_registrations: t`Upcoming event registrations`, open_service_jobs: t`Machine jobs not finished or collected`,
  };
  return labels[code] ?? t`Other open business`;
}
const errorText = (error: unknown) => (error instanceof StructuredApiError ? error.message : t`That did not work.`);

const isRecorded = (row: ErasureRow) => row.recorded_by !== null && row.recorded_by !== undefined;

/** Decision 2364: staff recorded this request, so say when the person heard of it. A warning, never a block. */
function RecordedNotice({ row }: { row: ErasureRow }) {
  const recent = row.told_at ? Date.now() - new Date(row.told_at).getTime() < 24 * 60 * 60 * 1000 : true;
  const told = row.told_at ? t`This person was told about the request on ${ph({ toldAt: formatDateTime(row.told_at) })}.`
    : t`This person was not told about the request. Make sure that they asked for it.`;
  return <div className={`grid gap-1 rounded-control border p-3 text-sm ${recent ? "border-warn" : "border-line"}`}>
    <p className="text-ink">{told}</p>
    {row.told_at && recent ? <p className="text-ink">{t`That is less than a day ago. Give them time to withdraw a request they did not make.`}</p> : null}
  </div>;
}

/** X29: members asking this space to erase their membership data. Money and the audit log stay. */
export function ErasureQueue({ makerspaceId }: { makerspaceId: number }) {
  const client = useQueryClient();
  const [page, setPage] = useState(1);
  const rows = useQuery({ queryKey: [...lifecycleKeys.erasure(makerspaceId), page], queryFn: () => lifecycleApi.erasure(makerspaceId, page) });
  useStepBackPage(rows, page, setPage);
  const count = rows.data?.count ?? 0;
  const [deciding, setDeciding] = useState<{ row: ErasureRow; decision: "approve" | "reject" } | null>(null);
  const [note, setNote] = useState("");
  const decide = useMutation({
    mutationFn: (target: { row: ErasureRow; decision: "approve" | "reject" }) =>
      lifecycleApi.decideErasure(target.row.id, target.decision, note.trim()),
    // UX-B: an approved erasure ends the membership, so the register and the roster refresh with the queue.
    onSuccess: () => { setDeciding(null); setNote(""); for (const queryKey of [lifecycleKeys.erasure(makerspaceId), ["membership-l4", makerspaceId, "register"], ["members", makerspaceId]]) void client.invalidateQueries({ queryKey }); },
    // Someone else may have decided it first (409): reload the queue so the row shows its real state.
    onError: () => { void client.invalidateQueries({ queryKey: lifecycleKeys.erasure(makerspaceId) }); },
  });
  // Each opening starts empty: a note written about one person must never reach another.
  const open = (row: ErasureRow, decision: "approve" | "reject") => { setNote(""); decide.reset(); setDeciding({ row, decision });
    if (decision === "approve") void client.invalidateQueries({ queryKey: lifecycleKeys.erasure(makerspaceId) }); };
  const rejecting = deciding?.decision === "reject";
  // The list is read again when the dialog opens; a refusal shows its own list until that has arrived.
  const refused = decide.error instanceof StructuredApiError && decide.error.code === "erasure_blocked" ? decide.error : null;
  const current = rows.data?.results?.find((row) => row.id === deciding?.row.id) ?? deciding?.row;
  const refusedFor = refused && (rows.isFetching || rows.isError) ? refused.body.blockers as ErasureBlocker[] | undefined : undefined;
  const blockers = rejecting ? [] : current?.blockers?.length ? current.blockers : refusedFor ?? [];
  return <Panel title={t`Erasure requests`}>
    <p className="mb-3 text-sm text-muted">{t`Approving anonymises what this space holds about the membership and ends it. Payment records and the audit log are kept; the account is never deleted.`}</p>
    {rows.isPending ? <LogoLoader label={t`Loading erasure requests…`} size={48} className="min-h-16 py-3" /> : null}
    {rows.isError ? <ErrorBlock error={rows.error} resource={t`erasure requests`} onRetry={() => { void rows.refetch(); }} /> : null}
    {rows.isSuccess && !count ? <EmptyState message={t`No erasure requests.`} /> : null}
    {rows.data?.results?.map((row) => <ListRow key={row.id} title={row.member_name || row.member_email} identity={{ kind: "icon", icon: "ShieldAlert", tone: "warn" }}
      meta={<>{formatDate(row.created_at)}{isRecorded(row) ? <> · {row.recorded_by ? t`Recorded by ${ph({ staffName: row.recorded_by })}` : t`Recorded by staff`}{row.member_note ? `: ${row.member_note}` : ""}</>
        : row.member_note ? ` · “${row.member_note}”` : ""}</>}
      right={row.status === "requested" ? <div className="flex flex-wrap gap-2">
        <button className="desk-button" type="button" onClick={() => open(row, "reject")}>{t`Reject`}</button>
        <button className="desk-button-primary" type="button" onClick={() => open(row, "approve")}>{t`Approve`}</button>
      </div> : <StatusPill tone={row.status === "approved" ? "success" : "neutral"} label={erasureStatusLabel(row.status)} />} />)}
    <Pagination page={page} pageSize={24} count={count} totalPages={Math.ceil(count / 24)} onChange={setPage} />
    <Modal open={Boolean(deciding)} onClose={() => { if (!decide.isPending) setDeciding(null); }}
      title={rejecting ? t`Reject erasure request` : t`Approve erasure request`}
      footer={<div className="flex flex-wrap justify-end gap-2">
        <button className="desk-button" type="button" disabled={decide.isPending} onClick={() => setDeciding(null)}>{t`Cancel`}</button>
        <button className={rejecting ? "desk-button-primary" : "desk-button-danger"} type="button"
          disabled={decide.isPending || (rejecting && !note.trim()) || blockers.length > 0} onClick={() => deciding && decide.mutate(deciding)}>
          {decide.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : rejecting ? t`Reject` : t`Approve and erase`}</button>
      </div>}>
      <div className="grid gap-3">
        {blockers.length ? <LiveStatus as="div" className="grid gap-2 rounded-control border border-warn p-3 text-sm">
          <p className="font-semibold text-ink">{t`You can't erase these records yet. This person still has open business here:`}</p>
          <ul className="list-disc ps-5 text-ink">{blockers.map((row) => <li key={row.code}>{t`${ph({ blocker: blockerLabel(row.code) })}: ${ph({ count: row.count })}`}</li>)}</ul>
          <p className="text-muted">{t`Finish these first, then approve the request.`}</p>
        </LiveStatus> : null}
        {!rejecting && current && isRecorded(current) ? <RecordedNotice row={current} /> : null}
        {!rejecting ? <p className="text-sm text-ink">{t`The membership ends now. Their record, titles, profile and application answers here are erased. This cannot be undone.`}</p> : null}
        <Field label={rejecting ? t`Note for the member (required)` : t`Note for the member (optional)`}>
          <textarea className="desk-input min-h-20" maxLength={500} value={note} onChange={(event) => setNote(event.target.value)} />
        </Field>
        {decide.error && !blockers.length ? <p role="alert" className="text-sm text-danger">{errorText(decide.error)}</p> : null}
      </div>
    </Modal>
  </Panel>;
}
