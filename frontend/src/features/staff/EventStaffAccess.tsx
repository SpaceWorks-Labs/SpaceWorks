import { ph, t } from "@lingui/core/macro";
import { eventPermissionLabel } from "./eventStaffPermissions";
import { useContext, useState } from "react";

import { ActionControl, Card, ErrorText, StatusBadge } from "../../components/ui";
import { isRetryable } from "../../lib/api/errors";
import { revokeGrantAction, revokeInviteAction, staffGrantName, staffGrantTitle } from "./staffGrantActions";
import { EventPermissionFields, RoleLabelField, roleLabelText, type RoleLabel } from "./EventPermissionFields";
import { useEventStaffGrantActions, useEventStaffGrants, useEventStaffInvites, type EventStaffGrant, type StaffGrantTarget } from "./eventStaffGrantsApi";
import type { EventPermission } from "./eventStaffPermissions";
import { eventErrorText } from "./eventUi";
import { EventInviteLimitFields, emptyInviteLimit, inviteLimitInput, inviteLimitText, useEventTracks, validateInviteLimit } from "./EventInviteLimitFields";
import { EventPanelPager } from "./EventPanelPager";
import { EventTimeZone, useEventDateTime } from "../events/EventTimeInput";
import { AccessLimitNote, useUnitLimited } from "./units/unitLimit";
import { LogoLoader } from "../../components/LogoLoader";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { useStepBackPage } from "../../lib/useStepBackPage";
import { useUnsavedForm, useUnsavedWork } from "../../lib/unsavedWork";

const permissionList = (permissions: string[]) => permissions.map(eventPermissionLabel).join(", ");
const rowCard = "grid min-w-0 gap-3 rounded-2xl border border-line bg-panel p-4";

export function EventStaffAccess({ target, makerspaceId }: { target: StaffGrantTarget; makerspaceId: number }) {
  const limited = useUnitLimited(makerspaceId);
  const [email, setEmail] = useState("");
  const [sendEmail, setSendEmail] = useState(true);
  const [permissions, setPermissions] = useState<EventPermission[]>([]);
  const [role, setRole] = useState<RoleLabel>("");
  const [grantPage, setGrantPage] = useState(1);
  const [invitePage, setInvitePage] = useState(1);
  const [link, setLink] = useState("");
  const [editing, setEditing] = useState<EventStaffGrant | null>(null);
  const [limit, setLimit] = useState(emptyInviteLimit);
  useUnsavedForm([email, permissions, role, limit]);
  const [problem, setProblem] = useState("");
  const timeZone = useContext(EventTimeZone);
  const dateTime = useEventDateTime();
  const trackQuery = useEventTracks(target.id, target.kind === "event");
  const tracks = trackQuery.data?.results ?? [];
  const grants = useEventStaffGrants(target, grantPage);
  useStepBackPage(grants, grantPage, setGrantPage);
  useUnsavedWork(editing !== null && JSON.stringify(editing) !== JSON.stringify(grants.data?.results.find(grant => grant.id === editing.id)));
  const invites = useEventStaffInvites(target, invitePage);
  useStepBackPage(invites, invitePage, setInvitePage);
  const { invite, update, revoke, revokeInvite } = useEventStaffGrantActions(target);
  const pending = invite.isPending || update.isPending || revoke.isPending || revokeInvite.isPending;
  const error = grants.error || invites.error || invite.error || update.error || revoke.error || revokeInvite.error;

  return <section className="grid gap-5 border-t border-line pt-5" aria-label={t`Staff access`}>
    <div><h3 className="title-section">{t`Staff access`}</h3>
      <p className="mt-1 text-sm text-muted">{target.kind === "event"
        ? t`Delegate selected operations for this event. Invitations expire after seven days. Recipients need a matching verified email.`
        : t`Delegate selected operations for this series. Invitations expire after seven days. Recipients need a matching verified email.`}</p>
    </div>
    {limited ? <AccessLimitNote /> : <Card><form className="grid gap-4" onSubmit={(event) => {
      event.preventDefault(); setLink("");
      const invalid = validateInviteLimit(limit);
      setProblem(invalid ?? "");
      if (invalid) return;
      invite.mutate({ email, send_email: sendEmail, permissions, ...(role ? { role_label: role } : {}), ...inviteLimitInput(limit) }, { onSuccess: (row) => {
        setLink(`${window.location.origin}/staff/event-invite#token=${encodeURIComponent(row.token)}`);
        // The raw token stays in this component's state, never in a query cache.
        invite.reset(); setEmail(""); setPermissions([]); setRole(""); setLimit(emptyInviteLimit);
      } });
    }}>
      <label className="grid gap-1 text-sm font-semibold text-ink">{t`Invite email`}<input className="desk-input w-full min-w-0 font-normal" type="email" autoComplete="email" value={email} required disabled={pending} onChange={(event) => setEmail(event.target.value)} /></label>
      <EventPermissionFields value={permissions} onChange={setPermissions} disabled={pending}
        onSpeakerPreset={() => { setPermissions(["check_in"]); setRole("speaker"); }} />
      <RoleLabelField value={role} onChange={setRole} disabled={pending} />
      <EventInviteLimitFields value={limit} onChange={(next) => { setLimit(next); setProblem(""); }} tracks={tracks} disabled={pending}
        hint={t`Leave these empty for access to every track at any time.`} />
      {/* Without the tracks this invitation would silently reach every track. */}
      {!trackQuery.data && trackQuery.error && isRetryable(trackQuery.error)
        ? <ErrorText resource={t`the tracks you can limit this invitation to`} onRetry={() => void trackQuery.refetch()} /> : null}
      {problem ? <p className="text-sm text-danger" role="alert">{problem}</p> : null}
      <label className="flex min-h-11 items-center gap-3 text-sm text-ink"><input type="checkbox" checked={sendEmail} disabled={pending} onChange={(event) => setSendEmail(event.target.checked)} />{t`Email the invitation link`}</label>
      <div className="flex justify-end"><button className="desk-button-primary" type="submit" disabled={pending || !permissions.length}>{invite.isPending ? t`Creating invitation…` : t`Invite staff`}</button></div>
    </form></Card>}
    {link ? <LiveStatus as="div" className="grid gap-3 rounded-xl border border-accent bg-accent-soft p-4">
      <label className="grid gap-1 text-sm font-semibold text-ink">{t`Invitation link (shown once)`}<input className="desk-input code-text w-full min-w-0 font-normal" readOnly value={link} onFocus={(event) => event.target.select()} /></label>
      <button className="desk-button justify-self-start" type="button" onClick={() => setLink("")}>{t`Dismiss link`}</button>
    </LiveStatus> : null}
    {grants.isLoading || invites.isLoading ? <LogoLoader size={48} className="min-h-24 py-3" /> : null}
    {error ? <p className="text-sm text-danger" role="alert">{eventErrorText(error)}</p> : null}
    <div className="grid gap-3"><h4 className="text-sm font-semibold text-ink">{t`Granted staff`}</h4>
      {grants.data?.results.length === 0 ? <p className="rounded-2xl border border-dashed border-line p-6 text-center text-sm text-muted">{t`No staff grants yet.`}</p> : null}
      {grants.data?.results.map((grant) => <article key={grant.id} className={`${rowCard} ${grant.revoked_at ? "border-dashed bg-surface" : ""}`}>
        <div className="flex min-w-0 flex-wrap items-center gap-3">
          <p className="title-section min-w-0 flex-1 break-words">{staffGrantTitle(grant)}</p>
          {roleLabelText(grant.role_label) ? <span className="rounded-full border border-info px-2 py-0.5 text-xs font-semibold text-info-ink">{roleLabelText(grant.role_label)}</span> : null}
          {grant.revoked_at ? <StatusBadge status="revoked" label={t`Revoked`} /> : null}
        </div>
        {editing?.id === grant.id ? <form className="grid gap-3" onSubmit={(event) => {
          event.preventDefault(); update.mutate({ id: grant.id, permissions: editing.permissions, role_label: editing.role_label ?? "",
            ...(grant.speaker_check_in ? { check_in_separately: Boolean(editing.check_in_separately) && editing.permissions.includes("check_in") } : {}) }, { onSuccess: () => setEditing(null) });
        }}><EventPermissionFields legend={t`Permissions for ${ph({ name: staffGrantName(grant) })}`} value={editing.permissions} disabled={pending} addable={limited ? grant.permissions : undefined} onChange={(next) => setEditing({ ...editing, permissions: next })} />
          {grant.speaker_check_in ? <div className="grid gap-1">
            <p className="text-sm text-muted">{t({ id: "events.team.speakerCheckIn", message: "Check-in comes from the speaker role and ends when they stop being a speaker. Unticking it here does not remove it while they speak." })}</p>
            <label className="flex min-h-11 items-center gap-3 text-sm text-ink"><input type="checkbox" checked={Boolean(editing.check_in_separately)} disabled={pending || !editing.permissions.includes("check_in") || (limited && !grant.check_in_separately)} onChange={(event) => setEditing({ ...editing, check_in_separately: event.target.checked })} />{t({ id: "events.team.checkInSeparately", message: "Also give check-in separately, so it stays after the speaker role ends" })}</label>
          </div> : null}
          <RoleLabelField label={t`Role label for ${ph({ name: staffGrantName(grant) })}`} value={editing.role_label ?? ""} disabled={pending} onChange={(next) => setEditing({ ...editing, role_label: next })} />
          <div className="flex flex-wrap gap-2"><button className="desk-button-primary" type="submit" disabled={pending || !editing.permissions.length}>{t`Save permissions`}</button><button className="desk-button" type="button" onClick={() => setEditing(null)}>{t`Cancel`}</button></div>
        </form> : <p className="text-sm text-muted">{permissionList(grant.permissions)}{grant.speaker_check_in && !grant.check_in_separately
          ? <span className="block">{t({ id: "events.team.fromSpeakerRole", message: "Check-in comes from the speaker role." })}</span> : null}</p>}
        {!grant.revoked_at ? <div className="flex flex-wrap gap-2"><button className="desk-button" type="button" disabled={pending} onClick={() => setEditing({ ...grant })}>{t`Edit ${ph({ name: staffGrantName(grant) })}`}</button><ActionControl action={revokeGrantAction(grant, pending, () => revoke.mutate(grant.id))} /></div> : null}
      </article>)}
      <EventPanelPager page={grantPage} setPage={setGrantPage} count={grants.data?.count} next={grants.data?.next} />
    </div>
    <div className="grid gap-3"><h4 className="text-sm font-semibold text-ink">{t`Invitations`}</h4>
      {invites.data?.results.length === 0 ? <p className="rounded-2xl border border-dashed border-line p-6 text-center text-sm text-muted">{t`No invitations yet.`}</p> : null}
      {invites.data?.results.map((row) => {
        const state = row.revoked_at ? "revoked" : row.redeemed_at ? "redeemed" : new Date(row.expires_at).getTime() <= Date.now() ? "expired" : "pending";
        const stateLabel = { pending: t`Pending`, redeemed: t`Redeemed`, revoked: t`Revoked`, expired: t`Expired` }[state];
        return <article key={row.id} className={`${rowCard} sm:flex sm:flex-wrap sm:items-center sm:justify-between`}>
          <div className="min-w-0"><div className="flex flex-wrap items-center gap-2"><p className="title-section">{t`Invitation #${ph({ id: row.id })}`}</p><StatusBadge status={state} label={stateLabel} /></div>
            <p className="mt-1 text-sm text-muted">{t`Expires ${ph({ expiresAt: dateTime(row.expires_at) })}`}</p>
            {inviteLimitText(row, tracks, timeZone) ? <p className="text-sm text-muted">{inviteLimitText(row, tracks, timeZone)}</p> : null}</div>
          {state === "pending" ? <ActionControl className="justify-self-start" action={revokeInviteAction(row.id, pending, () => revokeInvite.mutate(row.id))} /> : null}
        </article>;
      })}
      <EventPanelPager page={invitePage} setPage={setInvitePage} count={invites.data?.count} next={invites.data?.next} />
    </div>
  </section>;
}
