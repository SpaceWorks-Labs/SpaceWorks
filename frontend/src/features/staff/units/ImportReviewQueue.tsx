import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ConfirmDialog, EmptyState, ErrorText, ListRow, Pagination } from "../../../components/ui";
import { isSurfaceOff } from "../../../lib/api";
import { formatDate } from "../../../lib/format";
import { Panel } from "../panels/shared";
import { unitErrorText, unitKeys, unitsApi, useMemberUnits, type ImportReviewRow } from "./unitsApi";
import { LogoLoader } from "../../../components/LogoLoader";
import { StructuredApiError, isRetryable } from "../../../lib/api/errors";
import { useStepBackPage } from "../../../lib/useStepBackPage";
import { LiveStatus } from "../../../components/ui/LiveStatus";

/**
 * The unit lead's queue for imports run in verify mode: approve sends the normal invitation, reject
 * cancels the row and sends nothing. A unit-scoped lead sees only their own unit's rows; names and
 * emails arrive masked without a personal-data window.
 */
export function ImportReviewQueue({ makerspaceId }: { makerspaceId: number }) {
  const client = useQueryClient();
  const key = unitKeys.reviews(makerspaceId);
  const [page, setPage] = useState(1);
  const rows = useQuery({ queryKey: [...key, page], queryFn: () => unitsApi.reviews(makerspaceId, page), retry: false,
    placeholderData: keepPreviousData });
  useStepBackPage(rows, page, setPage);
  const count = rows.data?.count ?? 0;
  // Deciding the last row of the last page leaves that page gone.
  if (page > 1 && rows.error instanceof StructuredApiError && rows.error.status === 404) setPage(page - 1);
  const units = useMemberUnits(makerspaceId);
  const [rejecting, setRejecting] = useState<ImportReviewRow | null>(null);
  const decide = useMutation({
    mutationFn: ({ id, decision }: { id: number; decision: "approve" | "reject" }) => unitsApi.decideReview(makerspaceId, id, decision),
    onSuccess: () => {
      setRejecting(null);
      void client.invalidateQueries({ queryKey: key });
      void client.invalidateQueries({ queryKey: ["membership-l4", makerspaceId, "imported"] });
    },
  });
  if (isSurfaceOff(rows.error)) return null;
  const unitName = (id: number) => units.data?.units.find(unit => unit.id === id)?.name ?? t`Unit #${id}`;
  return <Panel title={t`Import review`}>
    <p className="mb-3 text-sm text-muted">{t`Rows imported for a unit lead to check. Approving one sends that person the usual invitation; rejecting cancels it and sends nothing.`}</p>
    {rows.isPending ? <LogoLoader label={t`Loading rows…`} size={48} className="min-h-16 py-3" /> : null}
    {rows.isError ? <ErrorText message={unitErrorText(rows.error)} onRetry={isRetryable(rows.error) ? () => void rows.refetch() : undefined} /> : null}
    {rows.isSuccess && !rows.data.results.length ? <EmptyState message={t`Nothing waiting for review.`} /> : null}
    <div className="grid gap-2">{rows.data?.results.map(row => {
      const pending = decide.isPending && decide.variables?.id === row.id;
      return <ListRow key={row.id} title={row.name} identity={{ kind: "avatar", name: row.name, seed: String(row.id) }}
        meta={<>{row.email} · {unitName(row.unit_id)} · {t`imported ${ph({ createdAt: formatDate(row.created_at) })}`}</>}
        right={<div className="flex flex-wrap gap-2">
          <button type="button" className="desk-button-primary min-h-11" disabled={decide.isPending}
            onClick={() => decide.mutate({ id: row.id, decision: "approve" })}>{pending && decide.variables?.decision === "approve" ? t`Approving…` : t`Approve`}</button>
          <button type="button" className="desk-button-danger-outline min-h-11" disabled={decide.isPending}
            onClick={() => { decide.reset(); setRejecting(row); }}>{t`Reject`}</button>
        </div>} />;
    })}</div>
    <Pagination page={page} pageSize={24} count={count} totalPages={Math.ceil(count / 24)} onChange={setPage} />
    {decide.data && decide.variables?.decision === "approve" ? <LiveStatus className="mt-2 text-sm text-ink">
      {decide.data.invited === false ? t`Approved. No invitation was sent: this person already has an open request.` : t`Approved and invited.`}</LiveStatus> : null}
    {decide.error && !rejecting ? <div className="mt-2"><ErrorText message={unitErrorText(decide.error)}
      onRetry={isRetryable(decide.error) ? () => { if (decide.variables) decide.mutate(decide.variables); } : undefined} /></div> : null}
    {/* UX-B P2: a reject cancels the row for good, so it is confirmed; a refusal shows inside the dialog. */}
    <ConfirmDialog open={rejecting !== null} tone="danger" title={t`Reject this imported row?`}
      message={t`The row for ${ph({ rejectingName: rejecting?.name ?? "" })} is cancelled and no invitation is sent. To add this person later, import them again.`}
      confirmLabel={decide.isPending ? t`Rejecting…` : decide.error && isRetryable(decide.error) ? t`Retry` : t`Reject`} pending={decide.isPending}
      error={decide.error ? new Error(unitErrorText(decide.error)) : undefined}
      onCancel={() => { setRejecting(null); decide.reset(); }}
      onConfirm={() => { if (rejecting && !decide.isPending) decide.mutate({ id: rejecting.id, decision: "reject" }); }} />
  </Panel>;
}
