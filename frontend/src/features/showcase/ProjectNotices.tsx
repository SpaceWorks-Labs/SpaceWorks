import { ph, t } from "@lingui/core/macro";
import { useState } from "react";

import { ConfirmDialog } from "../../components/ui";
import { removeTeammate } from "./api";
import { errorText } from "./errorText";
import {
  acceptInvite, declineInvite, liftBlock, markNoticesSeen, useNoticeMutation, useProjectNotices,
  type ProjectAddedNotice, type ProjectInviteNotice,
} from "./noticesApi";

const byWho = (name: string) => name || t`someone in your space`;

/**
 * The person's side of being put on a project (decision 987): who added them, pending invitations (minors), and the
 * owners they have blocked. Renders nothing while there is nothing to show, so most members never see it.
 * `onView` opens the project in the editor.
 */
export function ProjectNotices({ selfId, onView }: { selfId: number | null; onView: (projectId: number) => void }) {
  const notices = useProjectNotices(selfId);
  const seen = useNoticeMutation(selfId, markNoticesSeen);
  const accept = useNoticeMutation(selfId, acceptInvite);
  const decline = useNoticeMutation(selfId, declineInvite);
  const unblock = useNoticeMutation(selfId, liftBlock);
  const leave = useNoticeMutation(selfId, (row: ProjectAddedNotice) => removeTeammate({ id: row.project_id, userId: selfId! }));
  const [leaving, setLeaving] = useState<ProjectAddedNotice | null>(null);
  const [declining, setDeclining] = useState<ProjectInviteNotice | null>(null);
  // Read each list defensively: an older server (or a surface that does not carry the route) must never break the projects editor.
  const data = { invites: notices.data?.invites ?? [], added: notices.data?.added ?? [], blocks: notices.data?.blocks ?? [] };
  if (!data.invites.length && !data.added.length && !data.blocks.length) return null;
  const failure = decline.error ?? unblock.error ?? leave.error ?? seen.error;
  return <section className="grid gap-4 rounded-control border border-line p-3" aria-label={t`Project notices`}>
    <h3 className="text-sm font-semibold text-ink">{t`Project notices`}</h3>

    {data.invites.length ? <div className="grid gap-2">
      <h4 className="text-sm font-semibold text-ink">{t`Invitations to join a project`}</h4>
      <p className="text-xs text-muted">{t`Because you are under 18, nobody can add you to a project. You choose. Accepting also needs your guardian's consent.`}</p>
      <ul className="grid gap-2">{data.invites.map(row => <li key={row.project_id} className="flex flex-wrap items-center justify-between gap-2">
        <span className="min-w-0 break-words text-ink">{t`${ph({ personName: byWho(row.invited_by_name) })} invited you to ${ph({ title: row.title })}`}</span>
        <span className="flex flex-wrap gap-2">
          <button type="button" className="desk-button-primary" disabled={accept.isPending} onClick={() => accept.mutate(row.project_id)}>{t`Accept invitation to ${ph({ title: row.title })}`}</button>
          <button type="button" className="desk-button" disabled={decline.isPending} onClick={() => setDeclining(row)}>{t`Decline invitation to ${ph({ title: row.title })}`}</button>
        </span>
      </li>)}</ul>
      {accept.error ? <p role="alert" className="text-sm text-danger">{errorText(accept.error)}</p> : null}
    </div> : null}

    {data.added.length ? <div className="grid gap-2">
      <h4 className="text-sm font-semibold text-ink">{t`You were added to a project`}</h4>
      <ul className="grid gap-2">{data.added.map(row => <li key={row.project_id} className="flex flex-wrap items-center justify-between gap-2">
        <span className="min-w-0 break-words text-ink">{t`${ph({ personName: byWho(row.added_by_name) })} added you to ${ph({ title: row.title })}`}</span>
        <span className="flex flex-wrap gap-2">
          <button type="button" className="desk-button" onClick={() => onView(row.project_id)}>{t`View ${ph({ title: row.title })}`}</button>
          <button type="button" className="desk-button-danger" disabled={leave.isPending} onClick={() => setLeaving(row)}>{t`Leave ${ph({ title: row.title })}`}</button>
        </span>
      </li>)}</ul>
      <div><button type="button" className="desk-button-ghost" disabled={seen.isPending} onClick={() => seen.mutate(undefined)}>{t`Dismiss these notices`}</button></div>
    </div> : null}

    {data.blocks.length ? <div className="grid gap-2">
      <h4 className="text-sm font-semibold text-ink">{t`Blocked from adding you`}</h4>
      <p className="text-xs text-muted">{t`These people can no longer add you to their projects. Unblock someone to let them add you again.`}</p>
      <ul className="grid gap-2">{data.blocks.map(row => <li key={row.owner_id} className="flex flex-wrap items-center justify-between gap-2">
        <span className="break-words text-ink">{byWho(row.owner_name)}</span>
        <button type="button" className="desk-button" disabled={unblock.isPending} onClick={() => unblock.mutate(row.owner_id)}>{t`Unblock ${ph({ personName: byWho(row.owner_name) })}`}</button>
      </li>)}</ul>
    </div> : null}

    {failure ? <p role="alert" className="text-sm text-danger">{errorText(failure)}</p> : null}

    <ConfirmDialog open={leaving !== null} tone="danger" title={t`Leave this project?`} confirmLabel={t`Leave project`} pending={leave.isPending}
      message={leaving ? t`You will be removed from ${ph({ leavingTitle: leaving.title })} and it leaves your profile. ${ph({ personName: byWho(leaving.added_by_name) })} will not be able to add you to any project again until you unblock them under "Blocked from adding you".` : ""}
      onCancel={() => setLeaving(null)} onConfirm={() => leaving && leave.mutate(leaving, { onSettled: () => setLeaving(null) })} />
    <ConfirmDialog open={declining !== null} tone="danger" title={t`Decline this invitation?`} confirmLabel={t`Decline invitation`} pending={decline.isPending}
      message={declining ? t`${ph({ personName: byWho(declining.invited_by_name) })} will not be able to invite you to any project again until you unblock them.` : ""}
      onCancel={() => setDeclining(null)} onConfirm={() => declining && decline.mutate(declining.project_id, { onSettled: () => setDeclining(null) })} />
  </section>;
}
