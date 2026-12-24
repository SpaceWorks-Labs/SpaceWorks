import { t } from "@lingui/core/macro";
import { ListLayout } from "../../components/layouts";
import { QueryContent } from "../../components/layouts/LayoutFrame";
import { ConfirmDialog, ErrorText, Field, ListRow, Modal, Pagination, RelativeTime, StatusPill } from "../../components/ui";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { staffRequest } from "../../lib/api";
import type { Page } from "./PersonalInbox";
import { BoxArt } from "../../components/BoxSpinner";
import { isRetryable, placeFieldErrors } from "../../lib/api/errors";
import { useStepBackPage } from "../../lib/useStepBackPage";
type Suppression = { id: number; address_hash: string; reason: string; created_at: string };

export function SuppressionAdmin({ makerspaceId, embedded = false, dialogOpen, onDialogClose }: { makerspaceId: number; embedded?: boolean; dialogOpen?: boolean; onDialogClose?: () => void }) {
  const [removing, setRemoving] = useState<number | null>(null);
  const client = useQueryClient();
  const [address, setAddress] = useState("");
  const [reason, setReason] = useState("bounce");
  const [page, setPage] = useState(1);
  const key = ["notification-suppressions", makerspaceId];
  const path = `/integrations/makerspace/${makerspaceId}/email-suppressions`;
  const rows = useQuery({ queryKey: [...key, page], queryFn: () => staffRequest<Page<Suppression>>(`${path}?page=${page}`) });
  useStepBackPage(rows, page, setPage);
  const refresh = () => client.invalidateQueries({ queryKey: key });
  const add = useMutation({ mutationFn: () => staffRequest(path, { method: "POST", body: JSON.stringify({ address, reason }) }),
    onSuccess: () => { setAddress(""); onDialogClose?.(); refresh(); } });
  const remove = useMutation({ mutationFn: (id: number) => staffRequest(`${path}/${id}`, { method: "DELETE" }), onSuccess: refresh });
  const errors = placeFieldErrors(add.error, ["address", "reason"]);
  const state = { status: rows.isLoading ? "loading" as const : rows.error ? "error" as const : "ready" as const,
    error: isRetryable(rows.error) ? (t`Couldn't load suppressions. Try again.`) : (rows.error instanceof Error ? rows.error.message : t`This content is no longer available for your access.`), onRetry: isRetryable(rows.error) ? () => { void rows.refetch(); } : undefined };
  const form = (<>
    <form className="my-3 flex flex-wrap items-end gap-3" onSubmit={(event) => { event.preventDefault(); if (!add.isPending && address.trim()) add.mutate(); }}>
      <Field label={t`Email address`} error={errors.on("address")}><input className="desk-input" type="email" maxLength={254} required value={address} onChange={(e) => setAddress(e.target.value)} /></Field>
      <Field label={t`Reason`} error={errors.on("reason")}><select className="desk-input" value={reason} onChange={(e) => setReason(e.target.value)}><option value="bounce">{t`Hard bounce`}</option><option value="complaint">{t`Spam complaint`}</option></select></Field>
      <button className="desk-button-primary" disabled={add.isPending}>{add.isPending ? <><BoxArt size={16} mono />{t`Suppressing…`}</> : t`Suppress email`}</button>
      {errors.general ? <ErrorText message={errors.general} onRetry={isRetryable(add.error) ? () => add.mutate() : undefined} /> : null}
    </form>
  </>);
  const content = <div className="grid gap-4">
    <p className="text-sm text-muted">{t`Suppress addresses after hard bounces or spam complaints. This stops all space mail, including queued retries. Addresses stay private as keyed hashes.`}</p>
    {dialogOpen === undefined ? form : null}

    <QueryContent state={state} isEmpty={rows.data?.results.length === 0} empty={{ message: t`No suppressed addresses. Bounced or blocked addresses appear here.` }}>
      <div className="grid gap-3">{rows.data?.results.map(row => <ListRow key={row.id} title={row.reason === "bounce" ? t`Hard bounce` : t`Spam complaint`}
        meta={<span className="grid gap-1"><span className="break-all tabular-nums">{row.address_hash}</span><RelativeTime date={row.created_at} /></span>}
        right={<div className="flex items-center gap-3"><StatusPill label={t`Suppressed`} tone="warn" />
          <button className="desk-button" disabled={remove.isPending} onClick={() => { remove.reset(); setRemoving(row.id); }}>{t`Remove suppression`}</button></div>} />)}</div>
      <Pagination page={page} totalPages={Math.ceil((rows.data?.count ?? 0) / 24)} onChange={setPage} />
    </QueryContent>
    <Modal open={Boolean(dialogOpen)} title={t`Suppress an address`} onClose={() => { if (!add.isPending) onDialogClose?.(); }}>
      {form}
    </Modal>
    <ConfirmDialog open={removing !== null} title={t`Remove suppression?`} message={t`Mail to this address can resume. Continue only after resolving the delivery problem.`}
      confirmLabel={t`Remove suppression`} pending={remove.isPending} error={remove.error} onCancel={() => setRemoving(null)}
      onConfirm={() => { if (removing !== null) remove.mutate(removing, { onSuccess: () => setRemoving(null) }); }} />
  </div>;
  return embedded ? content : <ListLayout header={{ title: t`Suppressed addresses`, subtitle: t`Keep confirmed delivery problems out of the queue.` }}
    state={{ status: "ready" }} empty={{ message: t`No suppressed addresses.` }} body={{ kind: "rows", rows: content }} />;
}
