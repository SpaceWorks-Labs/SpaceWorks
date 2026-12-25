import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ConfirmDialog, EmptyState, ErrorText, StatusPill } from "../../../components/ui";
import { isRetryable } from "../../../lib/api/errors";
import { formatDate } from "../../../lib/format";
import { useStepBackPage } from "../../../lib/useStepBackPage";
import { guestErrorText } from "../../guestPasses/api";
import { MembershipPagination } from "../../staff/MembershipPagination";
import { communityKeys, communityStaffApi, type Consent, type MinorProfile } from "../api";
import { ChangedMinorNotice, changedMinor } from "./ChangedMinorNotice";
import { DeskConsentDialog, RecordMinorDialog } from "./MinorDialogs";
import { GuardianTermsPanel } from "./GuardianTermsPanel";
import { MinorConsentHistory } from "./MinorConsentHistory";
import { LogoLoader } from "../../../components/LogoLoader";
import { LiveStatus } from "../../../components/ui/LiveStatus";

/** Age and guardian as one message with named parts, never a `t` glued into a template (line-web-02-r2 F7, P2-F21). */
function minorSummaryText({ age, guardian_name, guardian_account_name, guardian_email }: MinorProfile) {
  const guardian = guardian_name || guardian_account_name || guardian_email;
  if (age !== null) return guardian ? t`Age ${age} · Guardian: ${guardian}` : t`Age ${age} · No guardian recorded`;
  return guardian ? t`Declared under age · Guardian: ${guardian}` : t`Declared under age · No guardian recorded`;
}

/** The connected account signs, not the typed name: said whenever the two are not the same person's details (decision 2291). */
function connectedAccountText({ guardian_user_id, guardian_account_name: name, guardian_account_email: email }: MinorProfile) {
  if (guardian_user_id === null || !(name || email)) return null;
  return email && name ? t`Signs with the account of ${name} (${email})` : t`Signs with the account of ${ph({ name: name || email || "" })}`;
}

/** After a save: can the guardian sign online, or only at the desk? Never says whether an account exists. */
function guardianNextStep({ guardian_link_sent, guardian_asked, guardian_user_id, guardian_email, consent_state, guardian_refused, user_name: name }: MinorProfile) {
  if (guardian_asked !== undefined) return guardian_asked ? t`We asked the guardian of ${name} to sign the consent again.`
    : t`The guardian of ${name} could not be asked. Record their signature at the desk.`;
  if (guardian_link_sent === undefined || guardian_user_id !== null || !guardian_email || consent_state === "valid") return null;
  if (guardian_refused) return t`${name} is saved. No link was sent, because the owner of ${guardian_email} said they are not the guardian.`;
  return guardian_link_sent ? t`${name} is saved. We sent ${guardian_email} a link to sign the consent online.`
    : t`${name} is saved, but no link could be sent to ${guardian_email}. Record the guardian's signature at the desk.`;
}

/**
 * Members › Minors (decision 223 k): who is recorded as under age, their guardian, and whether a
 * current consent is on file. Never the birth date. manage_members; publishing the consent text
 * needs manage_makerspace.
 */
export function MinorsDesk({ makerspaceId, canManageMakerspace, only = null, onShowAll }: {
  makerspaceId: number; canManageMakerspace: boolean; only?: number | null; onShowAll?: () => void;
}) {
  const client = useQueryClient();
  const [page, setPage] = useState(1);
  const [clearing, setClearing] = useState<MinorProfile | null>(null);
  const [recording, setRecording] = useState(false);
  const [editing, setEditing] = useState<MinorProfile | null>(null);
  const [consentFor, setConsentFor] = useState<MinorProfile | null>(null);
  const [historyFor, setHistoryFor] = useState<number | null>(null);
  const [lastConsent, setLastConsent] = useState<{ profile: number; consent: Consent } | null>(null);
  // Revoking the current consent refuses the minor again, so it is confirmed like the history list.
  const [revoking, setRevoking] = useState<{ minor: MinorProfile; consentId: number } | null>(null);
  const minors = useQuery({ queryKey: communityKeys.minors(makerspaceId, page, only), queryFn: () => communityStaffApi.minors(makerspaceId, page, only) });
  const leaving = useStepBackPage(minors, page, setPage);
  const [recorded, setRecorded] = useState<MinorProfile | null>(null);
  const refresh = () => client.invalidateQueries({ queryKey: communityKeys.all(makerspaceId) });
  const clear = useMutation({ mutationFn: (minor: MinorProfile) => communityStaffApi.clearMinor(makerspaceId, minor), onSuccess: () => { setClearing(null); return refresh(); },
    // The age may have been corrected meanwhile: show the record as it is now before asking again (screens-07 r5 F5).
    onError: (error) => { const current = changedMinor(error); if (current) { setClearing(current); void refresh(); } } });
  const changedSince = changedMinor(clear.error);
  const revoke = useMutation({ mutationFn: (consentId: number) => communityStaffApi.revokeConsent(makerspaceId, consentId),
    onSuccess: () => { setLastConsent(null); setRevoking(null); void refresh(); } });
  const sendLink = useMutation({ mutationFn: (minor: MinorProfile) => communityStaffApi.sendGuardianLink(makerspaceId, minor),
    onMutate: () => setRecorded(null), onSuccess: (profile) => { setRecorded(profile); void refresh(); } });
  const confirmRevoke = (minor: MinorProfile, consentId: number) => { revoke.reset(); setRevoking({ minor, consentId }); };
  const nextStep = recorded ? guardianNextStep(recorded) : null;
  const rows = minors.isError ? [] : minors.data?.results ?? [];
  return <div className="grid gap-5">
    <section aria-label={t`Minors`} className="grid gap-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="max-w-prose text-sm text-muted">{t`People under the adult age need a current guardian consent. Staff see an age or an "under age" declaration, never a birth date.`}</p>
        {minors.isSuccess ? <button type="button" className="desk-button-primary min-h-11" onClick={() => setRecording(true)}>{t`Record a minor`}</button> : null}
      </div>
      {nextStep ? <LiveStatus className={`text-sm [overflow-wrap:anywhere] ${recorded?.guardian_link_sent || recorded?.guardian_asked ? "text-success-ink" : "text-warn-ink"}`}>{nextStep}</LiveStatus> : null}
      {only && onShowAll ? <div className="flex flex-wrap items-center gap-3"><p className="text-sm text-muted">{t`Showing one record.`}</p>
        <button type="button" className="desk-button-ghost min-h-11" onClick={onShowAll}>{t`Show all minors`}</button></div> : null}
      {minors.isLoading ? <LogoLoader label={t`Loading minors…`} size={48} className="min-h-16 py-3" /> : null}
      {minors.isError && !leaving ? <ErrorText message={guestErrorText(minors.error)}
        onRetry={isRetryable(minors.error) ? () => void minors.refetch() : undefined} /> : null}
      {minors.isSuccess && !rows.length ? <EmptyState message={t`No minors recorded.`} /> : null}
      <ul className="grid gap-3">
        {rows.map((row) => <li key={row.id} className="flex flex-wrap items-start gap-3 rounded-2xl border border-line bg-panel p-4">
          <div className="min-w-0 flex-1 basis-56">
            <p className="title-section break-words">{row.user_name}</p>
            <p className="text-sm text-muted">{minorSummaryText(row)}</p>
            {connectedAccountText(row) ? <p className="text-sm text-muted [overflow-wrap:anywhere]">{connectedAccountText(row)}</p> : null}
            {row.guardian_email || row.guardian_phone ? <p className="text-sm text-muted [overflow-wrap:anywhere]">{[row.guardian_email, row.guardian_phone].filter(Boolean).join(" · ")}</p> : null}
            {row.guardian_refused && !row.cleared_at ? <p className="text-sm text-warn-ink">{t`This person said they are not the guardian. Enter another address, or take a signature at the desk.`}</p> : null}
            {row.current_consent_id !== null && !row.cleared_at ? <p className="text-sm text-muted">
              {row.current_consent_signed_at ? t`Current consent: version ${ph({ currentConsentVersion: row.current_consent_version ?? "" })}, signed ${ph({ date: formatDate(row.current_consent_signed_at) })}` : t`Current consent: version ${ph({ currentConsentVersion: row.current_consent_version ?? "" })}`}</p> : null}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {row.cleared_at ? <StatusPill label={t`No longer a minor`} />
              : row.consent_state === "valid" ? <StatusPill tone="success" label={row.consent_valid_until ? t`Consent until ${ph({ date: formatDate(row.consent_valid_until) })}` : t`Consent on file`} />
              : <StatusPill tone="warn" label={t`Consent needed`} />}
            {!row.cleared_at ? <>
              <button type="button" className="desk-button min-h-11" onClick={() => setEditing(row)}>{t`Edit record`}</button>
              <button type="button" className="desk-button min-h-11" onClick={() => setConsentFor(row)}>{t`Record desk signature`}</button>
              {row.guardian_email && row.guardian_user_id === null && !row.guardian_refused && row.consent_state === "none" ? <button type="button" className="desk-button min-h-11" disabled={sendLink.isPending}
                onClick={() => sendLink.mutate(row)}>{sendLink.isPending && sendLink.variables?.id === row.id ? t`Sending…` : t`Send link again`}</button> : null}
              {row.guardian_user_id !== null && !row.guardian_refused && row.consent_state === "none" ? <button type="button" className="desk-button min-h-11" disabled={sendLink.isPending}
                onClick={() => sendLink.mutate(row)}>{sendLink.isPending && sendLink.variables?.id === row.id ? t`Sending…` : t`Ask the guardian to sign again`}</button> : null}
              {row.current_consent_id !== null && lastConsent?.profile !== row.id ? <button type="button" className="desk-button-ghost min-h-11" disabled={revoke.isPending}
                onClick={() => { if (row.current_consent_id !== null) confirmRevoke(row, row.current_consent_id); }}>{t`Revoke consent`}</button> : null}
              <button type="button" className="desk-button-ghost min-h-11" disabled={clear.isPending} onClick={() => { clear.reset(); setClearing(row); }}>{t`No longer a minor`}</button>
            </> : null}
            <button type="button" className="desk-button-ghost min-h-11" aria-expanded={historyFor === row.id}
              onClick={() => setHistoryFor(historyFor === row.id ? null : row.id)}>{historyFor === row.id ? t`Hide consent history` : t`Consent history`}</button>
          </div>
          {sendLink.error && sendLink.variables?.id === row.id ? <div className="w-full"><ErrorText message={guestErrorText(sendLink.error)}
            onRetry={isRetryable(sendLink.error) ? () => sendLink.mutate(row) : undefined} /></div> : null}
          {lastConsent?.profile === row.id ? <LiveStatus as="div" className="flex w-full flex-wrap items-center gap-3 text-sm text-success-ink">
            {t`Consent recorded on version ${ph({ termsVersion: lastConsent.consent.terms_version })}.`}
            <button type="button" className="desk-button-ghost min-h-11" disabled={revoke.isPending} onClick={() => confirmRevoke(row, lastConsent.consent.id)}>{t`Undo: revoke this consent`}</button>
          </LiveStatus> : null}
          {historyFor === row.id ? <MinorConsentHistory makerspaceId={makerspaceId} profileId={row.id} /> : null}
        </li>)}
      </ul>
      <MembershipPagination label="minors" page={page} count={minors.data?.count} next={minors.data?.next} previous={minors.data?.previous} fetching={minors.isFetching} onPage={setPage} />
    </section>
    {minors.isSuccess ? <GuardianTermsPanel makerspaceId={makerspaceId} canPublish={canManageMakerspace} /> : null}
    <ConfirmDialog open={minors.isSuccess && Boolean(clearing)} tone="danger" title={t`No longer a minor`}
      confirmLabel={clear.error && isRetryable(clear.error) ? t`Retry` : t`No longer a minor`} pending={clear.isPending} error={changedSince ? null : clear.error}
      message={t`This person will no longer be subject to the minor rules. Their consent history will stay on record.`}
      onCancel={() => setClearing(null)} onConfirm={() => { if (clearing) clear.mutate(clearing); }}>{changedSince ? <ChangedMinorNotice minor={changedSince} summary={minorSummaryText(changedSince)} /> : null}</ConfirmDialog>
    <ConfirmDialog open={minors.isSuccess && Boolean(revoking)} tone="danger" title={revoking ? t`Revoke ${ph({ userName: revoking.minor.user_name })}'s consent?` : t`Revoke this consent?`}
      confirmLabel={revoke.error && isRetryable(revoke.error) ? t`Retry` : t`Revoke consent`} pending={revoke.isPending} error={revoke.error}
      message={t`The minor is refused again until a guardian signs a new consent. The revoked consent stays in the history.`}
      onCancel={() => { revoke.reset(); setRevoking(null); }} onConfirm={() => { if (revoking) revoke.mutate(revoking.consentId); }} />
    {minors.isSuccess && recording ? <RecordMinorDialog makerspaceId={makerspaceId} onClose={() => setRecording(false)} onSaved={(profile) => { setRecording(false); setRecorded(profile); void refresh(); }} /> : null}
    {minors.isSuccess && editing ? <RecordMinorDialog makerspaceId={makerspaceId} minor={editing} onClose={() => setEditing(null)} onSaved={(profile) => { setEditing(null); setRecorded(profile); void refresh(); }} /> : null}
    {minors.isSuccess && consentFor ? <DeskConsentDialog makerspaceId={makerspaceId} minor={consentFor} onClose={() => setConsentFor(null)}
      onSaved={(consent) => { setLastConsent({ profile: consentFor.id, consent }); setConsentFor(null); void refresh(); }} /> : null}
  </div>;
}
