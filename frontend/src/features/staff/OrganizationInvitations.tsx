import { Trans } from "@lingui/react/macro";
import { ph, t } from "@lingui/core/macro";
import { useRef, useState, type FormEvent } from "react";

import { invitationStateLabel, organizationActionLabel } from "./lifecycleLabels";
import { ActionControl, EmptyState, ErrorText, ListRow, RelativeTime, StatusPill, PagePager } from "../../components/ui";
import { NumberInput } from "../../components/ui/NumberInput";
import type { OrganizationDetail } from "./organizationsApi";
import {
  useCreateOrganizationInvitation,
  useOrganizationInvitations,
  useRevokeOrganizationInvitation,
} from "./organizationsApi";
import { LogoLoader } from "../../components/LogoLoader";
import { BoxArt } from "../../components/BoxSpinner";
import { useCopyText } from "../../lib/useCopyText";
import { isRetryable } from "../../lib/api/errors";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { useStepBackPage } from "../../lib/useStepBackPage";
import { useUnsavedForm } from "../../lib/unsavedWork";

function toggle(values: string[], value: string) {
  return values.includes(value) ? values.filter((item) => item !== value) : [...values, value];
}

export function OrganizationInvitations({ organization }: { organization: OrganizationDetail }) {
  const [page, setPage] = useState(1);
  const [governanceActions, setGovernanceActions] = useState<string[]>([]);
  const [grantedActions, setGrantedActions] = useState<string[]>([]);
  const [expiresInDays, setExpiresInDays] = useState(7);
  const [inviteeEmail, setInviteeEmail] = useState("");
  const sent = useUnsavedForm([governanceActions, grantedActions, expiresInDays, inviteeEmail]);
  const [rawToken, setRawToken] = useState<string | null>(null);
  const [replayed, setReplayed] = useState(false);
  const copy = useCopyText(t`Couldn't copy the link. Select it and copy it manually.`);
  const submitting = useRef(false);
  const operation = useRef<{ signature: string; key: string } | null>(null);
  const allowed = organization.governance_actions.includes("manage_organization_members");
  const canInvite = organization.is_active && organization.review_status === "approved";
  const invitations = useOrganizationInvitations(organization.id, page, allowed);
  useStepBackPage(invitations, page, setPage);
  const create = useCreateOrganizationInvitation(organization.id);
  const revoke = useRevokeOrganizationInvitation(organization.id);
  if (!allowed) return null;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!canInvite || submitting.current) return;
    submitting.current = true;
    setReplayed(false);
    const payload = { governance_actions: governanceActions, granted_actions: grantedActions, expires_in_days: expiresInDays,
      ...(inviteeEmail.trim() ? { invitee_email: inviteeEmail.trim() } : {}) };
    const signature = JSON.stringify(payload);
    if (operation.current?.signature !== signature) operation.current = { signature, key: crypto.randomUUID() };
    create.mutate(
      { ...payload, operationKey: operation.current.key },
      {
        onSuccess: (invitation) => {
          operation.current = null;
          sent();
          setReplayed(!("token" in invitation));
          setRawToken("token" in invitation ? invitation.token : null);
        },
        onSettled: () => { submitting.current = false; },
      },
    );
  }

  const redeemUrl = rawToken ? `${window.location.origin}/organization-invitations/redeem/${rawToken}` : "";
  return (
    <section className="rounded-xl border border-line bg-bg p-4" aria-labelledby="organization-invitations-heading">
      <h3 className="title-section" id="organization-invitations-heading">{t`Invitations`}</h3>
      <p className="mt-1 text-sm text-muted">{t`Each bearer link works once. Its token is shown only after creation.`}</p>
      {canInvite ? <form className="mt-4 grid gap-4" onSubmit={submit}>
        <fieldset><legend className="eyebrow mb-2">{t`Organization governance`}</legend><div className="flex flex-wrap gap-3">
          {organization.governance_actions.map((action) => <label className="flex min-h-11 items-center gap-3 rounded-xl border border-line p-4 text-sm has-checked:border-accent has-checked:bg-accent-soft" key={action}><input type="checkbox" checked={governanceActions.includes(action)} onChange={() => setGovernanceActions(toggle(governanceActions, action))} />{organizationActionLabel(action)}</label>)}
        </div></fieldset>
        <fieldset><legend className="eyebrow mb-2">{t`Makerspace actions`}</legend><div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {organization.granted_actions.map((action) => <label className="flex min-h-11 items-center gap-3 rounded-xl border border-line p-4 text-sm has-checked:border-accent has-checked:bg-accent-soft" key={action}><input type="checkbox" checked={grantedActions.includes(action)} onChange={() => setGrantedActions(toggle(grantedActions, action))} />{organizationActionLabel(action)}</label>)}
        </div></fieldset>
        <label className="grid max-w-md gap-1 text-sm font-semibold">{t`Invitee email (optional)`}<input className="desk-input font-normal" type="email" maxLength={254} value={inviteeEmail} onChange={(event) => setInviteeEmail(event.target.value)} /><span className="text-xs font-normal text-muted">{t`We email the link there, and to their own chat channels if they already have a verified account. Only a fingerprint of the address is kept.`}</span></label>
        <label className="grid max-w-48 gap-1 text-sm font-semibold">{t`Expires in days`}<NumberInput min={1} max={30} value={expiresInDays} onChange={setExpiresInDays} /></label>
        <button className="desk-button-primary w-fit" type="submit" disabled={create.isPending}>{create.isPending ? <><BoxArt size={16} mono />{t`Creating...`}</> : t`Create invitation`}</button>
        {create.error ? <p className="text-sm text-danger" role="alert">{create.error.message}</p> : null}
      </form> : <p className="mt-2 text-sm text-muted">{t`Only active, approved organizations can create invitations.`}</p>}
      {replayed ? <LiveStatus className="mt-3 text-sm text-muted">{t`This invitation was already created.`}</LiveStatus> : null}
      {canInvite && redeemUrl ? <div className="mt-4 rounded-xl border border-success bg-success-soft p-4 text-success-ink">
        <p className="font-semibold">{t`Copy this link now`}</p>
        <input className="desk-input mt-2 w-full code-text" readOnly value={redeemUrl} aria-label={t`Invitation link`}
          onFocus={(event) => event.currentTarget.select()} />
        <button className="desk-button mt-3" type="button" onClick={() => { void copy.copy(redeemUrl); }}>{copy.status === "copied" ? t`Copied` : t`Copy link`}</button>
        {copy.message ? <p role={copy.role} className="mt-2 text-sm">{copy.message}</p> : null}
      </div> : null}

      {invitations.isLoading ? <LogoLoader size={48} className="min-h-24 py-3" /> : null}
      {invitations.isError ? <ErrorText resource={t`invitations`} onRetry={isRetryable(invitations.error) ? () => { void invitations.refetch(); } : undefined} /> : null}
      {revoke.error ? <ErrorText message={revoke.error.message} /> : null}
      {invitations.data && !invitations.data.results.length ? <EmptyState message={canInvite ? t`No invitations yet. Create a link to bring in your team.` : t`No invitations yet.`} /> : null}
      {invitations.data?.results.length ? <div className="mt-5 grid gap-3">{invitations.data.results.map(invitation => <ListRow key={invitation.id}
        title={t`Invitation #${ph({ invitationId: invitation.id })}`} identity={{ kind: "icon", icon: "User", tone: "accent" }}
        meta={<><Trans>Expires <RelativeTime date={invitation.expires_at} inline /></Trans></>}
        right={<div className="flex flex-wrap items-center gap-3"><StatusPill label={invitationStateLabel(invitation.state)} tone={invitation.state === "active" ? "success" : "neutral"} />
          {invitation.state === "active" ? <ActionControl action={{ label: t`Revoke`, tone: "danger", disabled: revoke.isPending, disabledReason: t`Wait for the current revoke.`,
            confirm: { title: t`Revoke invitation?`, message: t`The link stops working for good. Create a new invitation if they still need to join.`, confirmLabel: t`Revoke` },
            onClick: () => revoke.mutate(invitation.id) }} /> : null}</div>} />)}</div> : null}
      {invitations.data ? <div className="mt-3"><PagePager page={page} setPage={setPage} count={invitations.data.count} next={invitations.data.next} /></div> : null}
    </section>
  );
}
