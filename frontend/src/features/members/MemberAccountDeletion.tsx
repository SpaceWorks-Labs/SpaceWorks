import { formatDate } from "../../lib/format";
import { ph, plural, t } from "@lingui/core/macro";
import { useState } from "react";
import { Field } from "../../components/ui/Field";
import { ErrorBlock } from "../../components/ui";
import { isRetryable, StructuredApiError } from "../../lib/api/errors";
import { AccountDeletionReauthentication } from "./AccountDeletionReauthentication";
import { AccountDeletionBlockers } from "./AccountDeletionBlockers";
import { useDeleteAccount, useDeletionPreview, type DeletionBlocker, type DeletionResult } from "./accountDeletionApi";
import { LogoLoader } from "../../components/LogoLoader";
import { BoxArt } from "../../components/BoxSpinner";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { ConfirmWordInput } from "../../components/ui/ConfirmWordInput";

export function AccountDeletionReceipt({ result }: { result: DeletionResult }) {
  return <section aria-labelledby="deletion-result-heading" className="grid gap-3">
    <h2 id="deletion-result-heading" className="title-panel">{t`Account deletion requested`}</h2>
    <LiveStatus as="p">{t`Your account is inactive and you have been signed out on all devices. Your account will be permanently removed on ${ph({ purgeAfter: formatDate(result.purge_after) })}.`}</LiveStatus>
    <p>{t`Accountability and financial records remain as described in the deletion notice. A makerspace migration or storage outage can delay identity removal.`}</p>
  </section>;
}

export function MemberAccountDeletion({ slug, onDeleted }: { slug: string; onDeleted: (result: DeletionResult) => void }) {
  const [confirmation, setConfirmation] = useState("");
  const preview = useDeletionPreview();
  const deletion = useDeleteAccount(onDeleted);
  const refusal = deletion.error instanceof StructuredApiError ? deletion.error.body.blockers as DeletionBlocker[] | undefined : undefined;
  const blockers = refusal || preview.data?.blockers || [];
  const ready = preview.data?.deletable && !blockers.length;
  const guestRecords = Object.values(preview.data?.guest_records ?? {}).reduce((sum, count) => sum + count, 0);
  const needsReauth = Boolean(preview.data?.reauth.required);
  const canDelete = ready && confirmation === "DELETE" && !needsReauth && !deletion.isPending;
  const submit = () => { if (canDelete) deletion.mutate(); };
  return <section aria-labelledby="account-deletion-heading" className="grid min-w-0 gap-4">
    <h3 id="account-deletion-heading" className="title-section">{t`Delete account`}</h3>
    <p>{t`This deletes your account across every makerspace. Sign-in ends immediately. Identity copies are archived before removal (90 days by default). Eligible accounts can be restored only before the purge deadline and before identity removal begins.`}</p>
    <details className="rounded-xl border border-line p-3"><summary className="min-h-11 cursor-pointer text-ink">{t`Records retained after deletion`}</summary>
      <p className="mt-2 text-sm text-muted">{t`Audit logs; payments, refunds, manual settlements and historical payer labels; accountability and return events; evidence metadata (photos follow evidence retention); machine usage, attendance certificates and feedback; staff notification emails, delivery-log text and staff actor snapshots on other members’ records. Notification logs and backups follow their existing retention periods.`}</p>
    </details>
    {guestRecords ? <p className="text-sm text-muted">{plural(guestRecords, {
      one: "# record you made without signing in, with your confirmed e-mail address, is cleared of your details too: a donation, pledge, order, issue report, event place, booking, machine job or loan.",
      other: "# records you made without signing in, with your confirmed e-mail address, are cleared of your details too: donations, pledges, orders, issue reports, event places, bookings, machine jobs and loans.",
    })}{" "}{t`Amounts stay, and a donation with a tax receipt keeps your name.`}</p> : null}
    <p className="text-sm text-muted">{t`If you used Apple, we will attempt to revoke its authorization. If no token is available or revocation fails, remove Space Works under Sign in with Apple in your Apple Account settings.`}</p>
    <a className="text-brand-ink underline" href="https://account.apple.com/account/manage">{t`Manage Sign in with Apple`}</a>
    {preview.isLoading ? <LogoLoader label={t`Checking account obligations…`} size={48} className="min-h-16 py-3" /> : null}
    {preview.error ? <div><p role="alert" className="text-danger">{preview.error.message}</p>{isRetryable(preview.error) ? <button type="button" className="desk-button" onClick={() => void preview.refetch()}>{t`Retry deletion check`}</button> : null}</div> : null}
    {blockers.length ? <><LiveStatus>{t`Resolve these items before deleting your account.`}</LiveStatus><AccountDeletionBlockers blockers={blockers} slug={slug} /></> : null}
    {ready && preview.data ? <>
      <LiveStatus className="text-sm text-muted">{preview.data.restorable ? t`Recovery during the archive window: ${ph({ restoreReason: preview.data.restore_reason })}` : t`This account cannot be restored: ${ph({ restoreReason: preview.data.restore_reason })}`}</LiveStatus>
      {needsReauth ? <AccountDeletionReauthentication methods={preview.data.reauth.methods} onVerified={() => { void preview.refetch(); }} /> : <LiveStatus>{t`Your recent sign-in is confirmed.`}</LiveStatus>}
      <form className="grid gap-3" onSubmit={event => { event.preventDefault(); submit(); }}>
        <Field label={t`Type DELETE to confirm`} hint={t`This affects your whole account and all makerspace memberships.`}><ConfirmWordInput value={confirmation} onChange={event => setConfirmation(event.target.value)} /></Field>
        <button className="desk-button-danger" disabled={!canDelete}>{deletion.isPending ? <><BoxArt size={16} mono />{t`Deleting account…`}</> : t`Delete account permanently`}</button>
      </form>
    </> : null}
    <ErrorBlock error={deletion.error} onRetry={canDelete ? submit : undefined} />
    {preview.data ? <button type="button" className="desk-button" disabled={preview.isFetching || deletion.isPending} onClick={() => { void preview.refetch(); }}>{t`Refresh deletion check`}</button> : null}
  </section>;
}
