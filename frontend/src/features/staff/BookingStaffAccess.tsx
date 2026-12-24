import { formatLocale } from "../../lib/format";
import { ph, t } from "@lingui/core/macro";
import { useState } from "react";

import { ConfirmDialog, ErrorText, Field, SettingsSection, StatusPill, PagePager } from "../../components/ui";
import { BookingPermissionFields } from "./BookingPermissionFields";
import { useBookingStaffGrantActions, useBookingStaffGrants, useBookingStaffInvites, type BookingStaffGrant, type StaffGrantTarget } from "./bookingStaffGrantsApi";
import { bookingPermissionLabel, type BookingPermission } from "./bookingStaffPermissions";
import { eventErrorText } from "./eventUi";
import { staffGrantName, staffGrantTitle } from "./staffGrantActions";
import { LogoLoader } from "../../components/LogoLoader";
import { BoxArt } from "../../components/BoxSpinner";
import { AccessLimitNote, useUnitLimited } from "./units/unitLimit";
import { useUnsavedWork } from "../../lib/unsavedWork";
import { useStepBackPage } from "../../lib/useStepBackPage";

export function BookingStaffAccess({ target, makerspaceId }: { target: StaffGrantTarget; makerspaceId: number }) {
  const limited = useUnitLimited(makerspaceId);
  const [email, setEmail] = useState("");
  useUnsavedWork(email !== "");
  const [sendEmail, setSendEmail] = useState(true);
  const [permissions, setPermissions] = useState<BookingPermission[]>([]);
  const [grantPage, setGrantPage] = useState(1);
  const [invitePage, setInvitePage] = useState(1);
  const [invitation, setInvitation] = useState<{ link: string; emailFailed: boolean } | null>(null);
  const [editing, setEditing] = useState<BookingStaffGrant | null>(null);
  // UX-PRO K6: revoking an account or an invitation asks first.
  const [revoking, setRevoking] = useState<{ kind: "grant" | "invite"; id: number; name: string } | null>(null);
  const grants = useBookingStaffGrants(target, grantPage);
  useStepBackPage(grants, grantPage, setGrantPage);
  const invites = useBookingStaffInvites(target, invitePage);
  useStepBackPage(invites, invitePage, setInvitePage);
  const { invite, update, revoke, revokeInvite } = useBookingStaffGrantActions(target);
  const pending = invite.isPending || update.isPending || revoke.isPending || revokeInvite.isPending;
  const error = grants.error || invites.error || invite.error || update.error || revoke.error || revokeInvite.error;

  return <SettingsSection title={t`Staff access`} description={t`Delegate selected operations for this resource. Invitations expire after seven days. Recipients need a matching verified email.`}>
    {limited ? <div className="py-5"><AccessLimitNote /></div> : <form className="grid gap-4 py-5" aria-label={t`Invite resource staff`} onSubmit={(event) => {
      event.preventDefault();
      if (pending || !permissions.length) return;
      invite.mutate({ email, send_email: sendEmail, permissions }, { onSuccess: (row) => {
        setInvitation({
          link: `${window.location.origin}/staff/booking-invite#token=${encodeURIComponent(row.token)}`,
          emailFailed: sendEmail && row.email_sent === false,
        });
        // The raw token stays in this component's state, never in a query cache.
        invite.reset(); setEmail(""); setPermissions([]);
      } });
    }}>
      <Field label={t`Invite email`}><input className="desk-input w-full" type="email" autoComplete="email" value={email} required disabled={pending} onChange={(event) => setEmail(event.target.value)} /></Field>
      <BookingPermissionFields value={permissions} onChange={setPermissions} disabled={pending} />
      <label className="flex min-h-11 items-center gap-2 text-sm text-ink"><input type="checkbox" checked={sendEmail} disabled={pending} onChange={(event) => setSendEmail(event.target.checked)} />{t`Email the invitation link`}</label>
      <button className="desk-button-primary justify-self-start" type="submit" disabled={pending || !permissions.length}>{invite.isPending ? <><BoxArt size={16} mono />{t`Creating invitation...`}</> : t`Invite staff`}</button>
    </form>}
    {invitation ? <div className="grid gap-3 py-5">
      {invitation.emailFailed ? <ErrorText message={t`The invitation was created, but its email could not be sent. Copy the link below and share it with the recipient.`} /> : null}
      <Field label={t`Invitation link (shown once)`}><input className="desk-input code-text w-full min-w-0 text-xs" readOnly value={invitation.link} onFocus={(event) => event.target.select()} /></Field>
      <button className="desk-button justify-self-start" type="button" onClick={() => setInvitation(null)}>{t`Dismiss link`}</button>
    </div> : null}
    {grants.isLoading || invites.isLoading ? <div className="py-5"><LogoLoader size={48} className="min-h-24 py-3" /></div> : null}
    {error ? <div className="py-5"><ErrorText message={eventErrorText(error)} /></div> : null}
    <div className="py-5"><h3 className="title-section">{t`Granted staff`}</h3>
      {grants.data?.results.length === 0 ? <p className="mt-2 text-sm text-muted">{t`No staff grants yet.`}</p> : null}
      <ul className="mt-2 divide-y divide-line">{grants.data?.results.map((grant) => <li key={grant.id} className="grid gap-3 py-4">
        <div className="flex flex-wrap items-center gap-2"><p className="text-sm font-semibold text-ink">{staffGrantTitle(grant)}</p>{grant.revoked_at ? <StatusPill label={t`Revoked`} tone="neutral" /> : null}</div>
        {editing?.id === grant.id ? <form className="grid gap-3" onSubmit={(event) => {
          event.preventDefault(); update.mutate({ id: grant.id, permissions: editing.permissions }, { onSuccess: () => setEditing(null) });
        }}><BookingPermissionFields legend={t`Permissions for ${ph({ name: staffGrantName(grant) })}`} value={editing.permissions} disabled={pending} addable={limited ? grant.permissions : undefined} onChange={(next) => setEditing({ ...editing, permissions: next })} />
          <div className="flex flex-wrap gap-2"><button className="desk-button-primary" disabled={pending || !editing.permissions.length}>{t`Save permissions`}</button><button className="desk-button" type="button" onClick={() => setEditing(null)}>{t`Cancel`}</button></div>
        </form> : <p className="text-sm text-muted">{grant.permissions.map(bookingPermissionLabel).join(", ")}</p>}
        {!grant.revoked_at ? <div className="flex flex-wrap gap-2"><button className="desk-button" type="button" disabled={pending} onClick={() => setEditing({ ...grant })}>{t`Edit ${ph({ name: staffGrantName(grant) })}`}</button><button className="desk-button-danger-outline" type="button" disabled={pending} onClick={() => setRevoking({ kind: "grant", id: grant.id, name: staffGrantName(grant) })}>{t`Revoke ${ph({ name: staffGrantName(grant) })}`}</button></div> : null}
      </li>)}</ul>
      <PageControls page={grantPage} previous={grants.data?.previous} count={grants.data?.count} next={grants.data?.next} onPage={setGrantPage} label={t`Staff grants`} />
    </div>
    <div className="py-5"><h3 className="title-section">{t`Invitations`}</h3>
      {invites.data?.results.length === 0 ? <p className="mt-2 text-sm text-muted">{t`No invitations yet.`}</p> : null}
      <ul className="mt-2 divide-y divide-line">{invites.data?.results.map((row) => {
        const state = row.revoked_at ? "Revoked" : row.redeemed_at ? "Redeemed" : new Date(row.expires_at).getTime() <= Date.now() ? "Expired" : "Pending";
        return <li key={row.id} className="flex flex-wrap items-center justify-between gap-3 py-4 text-sm">
          <div className="min-w-0"><div className="flex flex-wrap items-center gap-2"><p className="font-semibold text-ink">{t`Invitation #${ph({ id: row.id })}`}</p>
            <StatusPill label={({ Pending: t`Pending`, Redeemed: t`Redeemed`, Revoked: t`Revoked`, Expired: t`Expired` } as Record<string, string>)[state] ?? state} tone={state === "Pending" ? "warn" : state === "Redeemed" ? "success" : "neutral"} /></div>
            <p className="mt-1 text-muted">{t`Expires ${ph({ expiresAt: new Date(row.expires_at).toLocaleString(formatLocale()) })}`}</p></div>
          {state === "Pending" ? <button className="desk-button-danger-outline" type="button" disabled={pending} onClick={() => setRevoking({ kind: "invite", id: row.id, name: t`invitation #${ph({ id: row.id })}` })}>{t`Revoke invitation #${ph({ id: row.id })}`}</button> : null}
        </li>;
      })}</ul>
      <PageControls page={invitePage} previous={invites.data?.previous} count={invites.data?.count} next={invites.data?.next} onPage={setInvitePage} label={t`Invitations`} />
    </div>
    <ConfirmDialog open={revoking !== null} tone="danger" title={t`Revoke ${ph({ revokingName: revoking?.name ?? "" })}?`}
      message={revoking?.kind === "invite" ? t`The invitation link stops working. You can send a new invitation later.`
        : t`This person loses the delegated operations for this resource straight away.`}
      confirmLabel={t`Revoke`} pending={revoke.isPending || revokeInvite.isPending} onCancel={() => setRevoking(null)}
      onConfirm={() => {
        if (!revoking) return;
        const done = { onSettled: () => setRevoking(null) };
        if (revoking.kind === "grant") revoke.mutate(revoking.id, done); else revokeInvite.mutate(revoking.id, done);
      }} />
  </SettingsSection>;
}

function PageControls({ page, count, next, onPage }: {
  page: number; count: number | undefined; previous?: string | null; next?: string | null; onPage: (page: number) => void; label: string;
}) {
  return <div className="mt-3"><PagePager page={page} setPage={onPage} count={count} next={next} /></div>;
}
