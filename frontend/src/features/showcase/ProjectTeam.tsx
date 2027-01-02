import { ph, t } from "@lingui/core/macro";
import { useState } from "react";

import { ConfirmDialog } from "../../components/ui";
import { addTeammate, removeTeammate, usePendingInvites, useProjectMutation, useTeammateSearch } from "./api";
import { StructuredApiError } from "../../lib/api";
import { errorText } from "./errorText";
import type { ShowcaseProject } from "./types";
import { LiveStatus } from "../../components/ui/LiveStatus";

/** Owner-side wording for the add refusals: the hourly limit (429), and the generic 400 that also covers a block. */
function addFailure(error: unknown): string {
  if (error instanceof StructuredApiError && error.status === 429) return t`You are adding people too quickly. You can add up to 20 people an hour, so try again later.`;
  if (error instanceof StructuredApiError && error.status === 400 && error.body.account_id) {
    return t`${ph({ errorText: errorText(error) })} They may have left one of your projects or declined an invitation, which stops you adding them again, or they may not share a space with you.`;
  }
  return errorText(error);
}

/**
 * Teammates of a saved project. The owner adds people from their own spaces (they show the project on their
 * profile at once, no confirmation) and removes anyone; a teammate can only leave. `onLeft` closes the editor,
 * because a teammate who left can no longer read the project.
 */
export function ProjectTeam({ project, selfId, onLeft }: { project: ShowcaseProject & { id: number }; selfId: number | null; onLeft: () => void }) {
  const [query, setQuery] = useState("");
  const [removing, setRemoving] = useState<{ userId: number; name: string } | null>(null);
  const [leaving, setLeaving] = useState(false);
  const search = useTeammateSearch(query);
  const add = useProjectMutation(addTeammate);
  const remove = useProjectMutation(removeTeammate);
  const isOwner = Boolean(project.is_owner);
  const { invites, cancel, refresh } = usePendingInvites(project.id, selfId, isOwner);
  const pending = invites.data ?? [];
  const taken = new Set([project.owner?.account_id, ...project.teammates.map(person => person.account_id),
    ...pending.map(person => person.account_id)]);
  const results = (search.data?.results ?? []).filter(person => !taken.has(person.account_id));
  const [invited, setInvited] = useState(false);
  return <div className="grid gap-3">
    <span className="text-sm font-semibold text-ink">{t`Teammates`}</span>
    {project.teammates.length ? <ul className="grid gap-2">{project.teammates.map(person => <li key={person.account_id ?? person.display_name} className="flex flex-wrap items-center justify-between gap-2">
      <span className="break-words font-semibold text-ink">{person.display_name}{person.handle ? <span className="font-normal text-muted"> @{person.handle}</span> : null}</span>
      {isOwner && person.account_id !== undefined ? <button type="button" className="desk-button-ghost" disabled={remove.isPending}
        onClick={() => { remove.reset(); setRemoving({ userId: person.account_id!, name: person.display_name }); }}>{t`Remove ${ph({ personDisplayName: person.display_name })}`}</button> : null}
    </li>)}</ul> : <p className="text-sm text-muted">{t`No teammates yet.`}</p>}
    {isOwner ? <div className="grid gap-2">
      {invites.isLoading ? <LiveStatus className="text-sm text-muted">{t`Loading invitations…`}</LiveStatus> : null}
      {invites.error || cancel.error ? <p role="alert" className="text-sm text-danger">{errorText(invites.error ?? cancel.error)}</p> : null}
      {pending.length ? <div className="grid gap-2">
        <span className="text-sm font-semibold text-ink">{t`Pending invitations`}</span>
        <ul className="grid gap-2">{pending.map(invite => <li key={invite.id} className="flex flex-wrap items-center justify-between gap-2">
          <span className="break-words">{invite.display_name}</span>
          <button type="button" className="desk-button-ghost" disabled={cancel.isPending}
            onClick={() => cancel.mutate(invite.id, { onSuccess: () => setInvited(false) })}>{t`Cancel invitation for ${ph({ inviteDisplayName: invite.display_name })}`}</button>
        </li>)}</ul>
      </div> : null}
      <label className="grid gap-1 text-sm">{t`Add a teammate by name or handle`}
        <input className="desk-input sm:max-w-sm" value={query} onChange={event => setQuery(event.target.value)} /></label>
      <p className="text-xs text-muted">{t`You can add people from your own spaces. The project then shows on their profile too, and they can edit it.`}</p>
      {query.trim().length >= 2 && !search.isLoading && !results.length && !search.error ? <p className="text-sm text-muted">{t`No one found.`}</p> : null}
      {search.error ? <p role="alert" className="text-sm text-danger">{errorText(search.error)}</p> : null}
      <ul className="grid gap-2">{results.map(person => <li key={person.account_id} className="flex flex-wrap items-center justify-between gap-2">
        <span className="break-words text-ink">{person.display_name}{person.handle ? <span className="text-muted"> @{person.handle}</span> : null}</span>
        <button type="button" className="desk-button" disabled={add.isPending} onClick={() => person.account_id !== undefined && add.mutate({ id: project.id, accountId: person.account_id }, { onSuccess: saved => { setQuery(""); setInvited(!(saved as ShowcaseProject).teammates.some((mate: { account_id?: number }) => mate.account_id === person.account_id)); void refresh(); } })}>{t`Add ${ph({ personDisplayName: person.display_name })}`}</button>
      </li>)}</ul>
    </div> : selfId !== null ? <div><button type="button" className="desk-button-danger" disabled={remove.isPending}
      onClick={() => { remove.reset(); setLeaving(true); }}>{t`Leave project`}</button></div> : null}
    {invited ? <LiveStatus className="text-sm text-ink">{t`Invitation sent. This person is under 18, so they are not on the project until they and their guardian accept.`}</LiveStatus> : null}
    {add.error ? <p role="alert" className="text-sm text-danger">{addFailure(add.error)}</p> : null}
    <ConfirmDialog open={removing !== null} tone="danger" title={t`Remove teammate?`} confirmLabel={t`Remove`}
      message={removing ? t`Remove ${ph({ removingName: removing.name })} from ${ph({ projectTitle: project.title })}?` : ""} pending={remove.isPending}
      error={remove.error ? new Error(errorText(remove.error)) : undefined} onCancel={() => setRemoving(null)}
      onConfirm={() => removing && remove.mutate({ id: project.id, userId: removing.userId }, { onSuccess: () => setRemoving(null) })} />
    <ConfirmDialog open={leaving} tone="danger" title={t`Leave this project?`} confirmLabel={t`Leave project`}
      message={t`You will be removed from ${ph({ projectTitle: project.title })} and it leaves your profile. The project owner will not be able to add you to any project again until you unblock them under "Blocked from adding you".`}
      pending={remove.isPending} error={remove.error ? new Error(errorText(remove.error)) : undefined} onCancel={() => setLeaving(false)}
      onConfirm={() => selfId !== null && remove.mutate({ id: project.id, userId: selfId }, { onSuccess: onLeft })} />
  </div>;
}
