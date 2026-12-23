import { formatDate } from "../../../lib/format";
import { t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { EmptyState, ErrorBlock, Field, ListRow, Modal, Pagination, StatusPill } from "../../../components/ui";
import { LogoLoader } from "../../../components/LogoLoader";
import { StructuredApiError } from "../../../lib/api";
import { lifecycleApi, lifecycleKeys, type ErasureRow } from "../membershipLifecycleApi";
import { Panel } from "../panels/shared";
import { BoxArt } from "../../../components/BoxSpinner";

function erasureStatusLabel(status: string) {
  return status === "approved" ? t`Approved` : status === "rejected" ? t`Rejected` : status === "requested" ? t`Requested` : t`Closed`;
}
const errorText = (error: unknown) => (error instanceof StructuredApiError ? error.message : t`That did not work.`);

/** X29: members asking this space to erase their membership data. Money and the audit log stay. */
export function ErasureQueue({ makerspaceId }: { makerspaceId: number }) {
  const client = useQueryClient();
  const [page, setPage] = useState(1);
  const rows = useQuery({ queryKey: [...lifecycleKeys.erasure(makerspaceId), page], queryFn: () => lifecycleApi.erasure(makerspaceId, page) });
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
  const open = (row: ErasureRow, decision: "approve" | "reject") => { setNote(""); decide.reset(); setDeciding({ row, decision }); };
  const rejecting = deciding?.decision === "reject";
  return <Panel title={t`Erasure requests`}>
    <p className="mb-3 text-sm text-muted">{t`Approving anonymises what this space holds about the membership and ends it. Payment records and the audit log are kept; the account is never deleted.`}</p>
    {rows.isPending ? <LogoLoader label={t`Loading erasure requests…`} size={48} className="min-h-16 py-3" /> : null}
    {rows.isError ? <ErrorBlock error={rows.error} resource={t`erasure requests`} onRetry={() => { void rows.refetch(); }} /> : null}
    {rows.isSuccess && !count ? <EmptyState message={t`No erasure requests.`} /> : null}
    {rows.data?.results?.map((row) => <ListRow key={row.id} title={row.member_name || row.member_email} identity={{ kind: "icon", icon: "ShieldAlert", tone: "warn" }}
      meta={<>{formatDate(row.created_at)}{row.member_note ? ` · “${row.member_note}”` : ""}</>}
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
          disabled={decide.isPending || (rejecting && !note.trim())} onClick={() => deciding && decide.mutate(deciding)}>
          {decide.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : rejecting ? t`Reject` : t`Approve and erase`}</button>
      </div>}>
      <div className="grid gap-3">
        {!rejecting ? <p className="text-sm text-ink">{t`The membership ends now. Their record, titles, profile and application answers here are erased. This cannot be undone.`}</p> : null}
        <Field label={rejecting ? t`Note for the member (required)` : t`Note for the member (optional)`}>
          <textarea className="desk-input min-h-20" maxLength={500} value={note} onChange={(event) => setNote(event.target.value)} />
        </Field>
        {decide.error ? <p role="alert" className="text-sm text-danger">{errorText(decide.error)}</p> : null}
      </div>
    </Modal>
  </Panel>;
}
