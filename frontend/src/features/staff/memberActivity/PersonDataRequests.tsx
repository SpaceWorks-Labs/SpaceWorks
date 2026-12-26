import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { BoxArt } from "../../../components/BoxSpinner";
import { ErrorBlock, Field, Modal, StatusPill } from "../../../components/ui";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { staffRequest } from "../../../lib/api";
import { formatDateTime, formatTime } from "../../../lib/format";
import { lifecycleKeys } from "../membershipLifecycleApi";

// Hand-typed from backend/apps/admin_api/views_member_privacy_requests.py until the client is regenerated.
type Prepared = { failure_code?: string; id: string; status: "pending" | "running" | "available" | "failed"; created_at: string; expires_at: string };
type State = { can_download: boolean; can_record_erasure: boolean; person_link?: string; latest_reason?: string; latest: Prepared | null };
type Ask = "export" | "erasure";

function statusOf(job: Prepared): { label: string; tone: "success" | "danger" | "neutral" | "warn" } {
  if (job.status === "failed") return { label: t`Failed`, tone: "danger" };
  if (job.status !== "available") return { label: t`Preparing`, tone: "warn" };
  return new Date(job.expires_at).getTime() <= Date.now() ? { label: t`Expired`, tone: "neutral" } : { label: t`Ready`, tone: "success" };
}

/** Why a file was not made, and what to do; staff see it because nobody else is told (persona-fx-setup-r3 F5). */
function failureText(code: string | undefined) {
  if (code === "quota_exceeded") return t`This space reached its data export limit, so no file was made.`;
  if (code === "deadline_exceeded") return t`The export took too long, so no file was made. You can prepare it again.`;
  if (code === "storage_error") return t`The file could not be stored. You can prepare it again.`;
  return t`The export failed, so no file was made. You can prepare it again.`;
}

/**
 * Decision 2125: a person asked by e-mail or at the desk for their data, or to be erased. Staff start the same
 * export and the same erasure request the person could start alone. The file goes to the person's own Your data;
 * only a walk-in's, who has no sign-in, is opened here to hand over.
 */
export function PersonDataRequests({ makerspaceId, userId }: { makerspaceId: number; userId: number }) {
  const client = useQueryClient();
  const base = `/admin/makerspaces/${makerspaceId}/members/${userId}`;
  const queryKey = ["member-activity", makerspaceId, userId, "data-requests"];
  const state = useQuery({ queryKey, retry: false, queryFn: ({ signal }) => staffRequest<State>(`${base}/data-export`, { signal }),
    refetchInterval: query => ["pending", "running"].includes(query.state.data?.latest?.status ?? "") ? 5000 : false });
  const [asking, setAsking] = useState<Ask | null>(null);
  const [reason, setReason] = useState("");
  const send = useMutation({
    mutationFn: (kind: Ask) => staffRequest<void>(`${base}/${kind === "export" ? "data-export" : "erasure-request"}`,
      { method: "POST", body: JSON.stringify({ reason: reason.trim() }) }),
    onSuccess: () => {
      setAsking(null);
      void client.invalidateQueries({ queryKey });
      void client.invalidateQueries({ queryKey: lifecycleKeys.erasure(makerspaceId) });
    },
  });
  const file = useMutation({ mutationFn: (id: string) =>
    staffRequest<{ url: string; expires_at: string }>(`${base}/data-export/${id}/download`, { method: "POST" }) });
  if (!state.data) return null;
  const { latest, can_download: walkIn, can_record_erasure: canErase, person_link: personLink, latest_reason: preparedReason } = state.data;
  const status = latest ? statusOf(latest) : null;
  const open = (kind: Ask) => { setReason(""); send.reset(); setAsking(kind); };
  const exporting = asking === "export";
  return <section className="grid min-w-0 gap-3 rounded-control border border-line bg-panel p-3" aria-label={t`Data requests`}>
    <h3 className="title-section">{t`Data requests`}</h3>
    <p className="text-sm text-muted">{t`For a request this person made by email or at the desk.`}</p>
    <div className="flex flex-wrap gap-2">
      <button type="button" className="desk-button" onClick={() => open("export")}>{t`Prepare this person's data export`}</button>
      {canErase ? <button type="button" className="desk-button" onClick={() => open("erasure")}>{t`Record an erasure request`}</button> : null}
    </div>
    {latest && status ? <p className="flex flex-wrap items-center gap-2 text-sm text-ink">
      {t`Data export of ${ph({ preparedAt: formatDateTime(latest.created_at) })}`}<StatusPill tone={status.tone} label={status.label} /></p> : null}
    {latest && preparedReason ? <p className="break-words text-sm text-muted">{t`Why it was prepared: ${ph({ reason: preparedReason })}`}</p> : null}
    {latest?.status === "failed" ? <p className="text-sm text-danger">{failureText(latest.failure_code)}</p> : null}
    {latest && status?.tone === "success" ? walkIn
      ? <button type="button" className="desk-button w-fit" disabled={file.isPending} onClick={() => file.mutate(latest.id)}>{t`Prepare download link`}</button>
      : <p className="text-sm text-muted">{t`The file is in this person's own account, under Your data. Staff can't open it.`}</p> : null}
    {personLink ? <div className="grid gap-1 text-sm text-ink"><p>{t`This space is paused, so the person can't open Your data there. Send them this link. They sign in and download the file.`}</p>
      <a className="min-h-11 break-all py-2 underline" href={personLink}>{personLink}</a></div> : null}
    {file.data ? <p className="flex flex-wrap items-center gap-3 text-sm text-muted">
      <a className="desk-button-primary" href={file.data.url} rel="noreferrer">{t`Download ZIP`}</a>
      <span>{t`This link expires at ${ph({ expiresAt: formatTime(file.data.expires_at) })}.`}</span></p> : null}
    <ErrorBlock error={file.error} />
    {send.isSuccess && !asking ? <LiveStatus className="text-sm text-muted">{send.variables === "export"
      ? t`The export is being prepared.` : t`Erasure request recorded. Decide it in Members › Titles and links.`}</LiveStatus> : null}
    <Modal open={asking !== null} busy={send.isPending} onClose={() => setAsking(null)}
      title={exporting ? t`Prepare this person's data export` : t`Record an erasure request`}
      footer={<div className="flex flex-wrap justify-end gap-2">
        <button className="desk-button" type="button" disabled={send.isPending} onClick={() => setAsking(null)}>{t`Cancel`}</button>
        <button className="desk-button-primary" type="button" disabled={send.isPending || !reason.trim()} onClick={() => asking && send.mutate(asking)}>
          {send.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : exporting ? t`Prepare export` : t`Record request`}</button>
      </div>}>
      <div className="grid gap-3">
        <p className="text-sm text-ink">{!exporting ? walkIn ? t`Nothing is erased yet. The request joins your erasure requests, where you approve or reject it.`
          : t`Nothing is erased yet. This person is told now, so they can withdraw a request they did not make. You approve or reject it in your erasure requests.`
          : walkIn ? t`This person has no sign-in, so you can download the file here and hand it over.`
            : t`This person is told when the file is ready and downloads it from their own account.`}</p>
        <Field label={t`How and when did they ask?`} hint={t`For example: request received by email on 3 March. Kept in the audit log.`}>
          <textarea className="desk-input min-h-20" maxLength={500} value={reason} onChange={event => { setReason(event.target.value); send.reset(); }} />
        </Field>
        <ErrorBlock error={send.error} />
      </div>
    </Modal>
  </section>;
}
