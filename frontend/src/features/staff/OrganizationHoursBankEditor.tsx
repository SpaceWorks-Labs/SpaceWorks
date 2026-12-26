import { LogoLoader } from "../../components/LogoLoader";
import { ph, t } from "@lingui/core/macro";
import { useEffect, useState, type FormEvent } from "react";

import { ErrorBlock, Field, PagePager } from "../../components/ui";
import { formatDate } from "../../lib/format";
import { boxText, shownBoxText, typedNumberOrNaN } from "../../lib/typedNumber";
import { isRetryable } from "../../lib/api/errors";
import { groupedChanges } from "../../lib/groupedChanges";
import { changedOnly } from "../../lib/keepTyped";
import { ChangedElsewhereNote } from "../../components/ui/ChangedElsewhereNote";
import { useServerDraft } from "../../lib/useServerDraft";
import { useStepBackPage } from "../../lib/useStepBackPage";
import { OrganizationHoursLedgerTable, minutesToHours } from "./OrganizationHoursLedgerTable";
import {
  useOrganizationHoursBank, useOrganizationHoursLedger, useOrganizationHoursWrites, type HoursPeriod,
} from "./organizationHoursApi";
import { BoxArt } from "../../components/BoxSpinner";
import { WholeSpaceFieldset } from "./units/unitLimit";
import { organizationHoursRefusalText } from "./organizationHoursRefusals";

/** One rule: so many hours in each period (screens-04-r4 F1). */
const DRAFT_RULE = [["hours", "period"]] as const;
const RULE = [["allowance_minutes", "period"]] as const;
const MAX_HOURS = 100000;
/** NaN while the box is empty or unreadable. A stored third of an hour is shown with all its decimals, so they are allowed. */
const toMinutes = (hours: string) => Math.round(typedNumberOrNaN(hours, 20, "en-US") * 60);

/**
 * Open item B13: the staff editor of an organization's hours bank at one space. Bookings made for the
 * organization use these hours first and only the remainder is charged. Staff set the allowance (and whether it
 * resets monthly or yearly), grant or adjust hours with a reason, and read the append-only ledger.
 */
export function OrganizationHoursBankEditor({ makerspaceId, organizationId }: { makerspaceId: number; organizationId: number }) {
  const bank = useOrganizationHoursBank(makerspaceId, organizationId);
  const [page, setPage] = useState(1);
  const ledger = useOrganizationHoursLedger(makerspaceId, organizationId, page);
  useStepBackPage(ledger, page, setPage);
  const { saveAllowance, adjust } = useOrganizationHoursWrites(makerspaceId, organizationId);
  // Granting hours refetches the bank; an unsaved allowance must survive it (screens-01b F23).
  const allowance = useServerDraft({ hours: String((bank.data?.allowance_minutes ?? 0) / 60), period: bank.data?.period ?? "none" as HoursPeriod }, DRAFT_RULE);
  const { hours, period } = allowance.value;
  const [delta, setDelta] = useState("");
  const [reason, setReason] = useState("");
  useEffect(() => setPage(1), [organizationId, makerspaceId]);
  if (bank.isPending) return <LogoLoader label={t`Loading hours bank…`} size={48} className="min-h-16 py-3" />;
  if (bank.isError && isRetryable(bank.error)) return <ErrorBlock error={bank.error} resource={t`the hours bank`} onRetry={() => { void bank.refetch(); }} />;
  if (bank.isError) return <p role="alert" className="text-sm text-danger">{t`The hours bank is unavailable for this organization.`}</p>;
  const data = bank.data;
  const typedRule = { allowance_minutes: toMinutes(hours), period };
  const loadedRule = { allowance_minutes: toMinutes(allowance.loaded.hours), period: allowance.loaded.period };
  const allowanceValid = typedRule.allowance_minutes >= 0 && typedRule.allowance_minutes <= MAX_HOURS * 60;
  const allowanceReady = Object.keys(changedOnly(typedRule, loadedRule)).length > 0 && allowanceValid;
  const adjustReady = !Number.isNaN(toMinutes(delta)) && toMinutes(delta) !== 0 && reason.trim().length > 0;
  const saveSubmit = (event: FormEvent) => {
    event.preventDefault();
    if (allowanceReady) saveAllowance.mutate(() => groupedChanges(typedRule, loadedRule, RULE,
      async () => (await bank.refetch({ throwOnError: true })).data!), { onSuccess: () => allowance.saved(allowance.value) });
  };
  const adjustSubmit = (event: FormEvent) => {
    event.preventDefault();
    if (!adjustReady) return;
    const minutes = toMinutes(delta);
    adjust.mutate({ entry: minutes > 0 ? "grant" : "adjust", minutes, reason: reason.trim() },
      { onSuccess: () => { setDelta(now => now === delta ? "" : now); setReason(now => now === reason ? "" : now); setPage(1); } });
  };
  const left = minutesToHours(data.remaining_minutes);
  const pool = minutesToHours(data.pool_minutes);
  return <section aria-labelledby="org-hours-title" className="mb-4 grid gap-3 rounded-lg border border-line p-3">
    <h4 id="org-hours-title" className="title-section">{t`Organization hours bank`}</h4>
    <p className="text-xs text-muted">{t`Bookings made for this organization use these hours first; only the rest is charged. Cancelling returns the hours.`}</p>
    <p role="status" className="text-sm">
      {data.configured ? <><span className="tabular-nums">{t`${left} h left of ${pool} h`}</span>
        {data.period_ends_at ? <span className="text-muted">{t` · resets ${ph({ periodEndsAt: formatDate(data.period_ends_at) })}`}</span> : null}</>
        : t`No allowance set yet, so bookings for this organization use no included hours.`}
    </p>
    {/* These hours count in every room, so staff limited to one unit only read them. */}
    <WholeSpaceFieldset makerspaceId={makerspaceId}><div className="grid gap-3">
    <form className="grid gap-3 sm:grid-cols-3" data-unwatched="" onSubmit={saveSubmit}>
      <Field label={t`Allowance (hours per period)`} error={allowanceValid ? undefined : t`Enter a number from 0 to ${MAX_HOURS}.`}>
        <input className="desk-input" type="number" inputMode="decimal" min={0} max={MAX_HOURS} step="any" value={shownBoxText(hours)}
          onChange={event => { const text = boxText(event.target); allowance.set(current => ({ ...current, hours: text })); }} /></Field>
      <Field label={t`Resets`}>
        <select className="desk-input" value={period} onChange={event => allowance.set(current => ({ ...current, period: event.target.value as HoursPeriod }))}>
          <option value="none">{t`Never (one pool)`}</option>
          <option value="monthly">{t`Every calendar month`}</option>
          <option value="yearly">{t`Every calendar year`}</option>
        </select></Field>
      <div className="flex items-end">
        <button type="submit" className="desk-button-primary w-full sm:w-fit" disabled={!allowanceReady || saveAllowance.isPending}>
          {saveAllowance.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Save allowance`}</button></div>
      <ChangedElsewhereNote show={allowance.changedElsewhere && !saveAllowance.isPending} />
      {saveAllowance.error ? <p role="alert" className="text-sm text-danger sm:col-span-3">{organizationHoursRefusalText(saveAllowance.error)}</p> : null}
    </form>
    {data.configured ? <form className="grid gap-3 sm:grid-cols-3" onSubmit={adjustSubmit}>
      <Field label={t`Grant or adjust (hours, negative to remove)`} error={delta && Number.isNaN(toMinutes(delta)) ? t`Enter a number.` : undefined}>
        <input className="desk-input" type="number" inputMode="decimal" step="any" value={shownBoxText(delta)}
          onChange={event => setDelta(boxText(event.target))} /></Field>
      <Field label={t`Reason`}>
        <input className="desk-input" maxLength={500} value={reason} onChange={event => setReason(event.target.value)} /></Field>
      <div className="flex items-end">
        <button type="submit" className="desk-button w-full sm:w-fit" disabled={!adjustReady || adjust.isPending}>
          {adjust.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Add to ledger`}</button></div>
      {adjust.error ? <p role="alert" className="text-sm text-danger sm:col-span-3">{organizationHoursRefusalText(adjust.error)}</p> : null}
    </form> : null}
    </div></WholeSpaceFieldset>
    <h5 className="text-sm font-semibold">{t`Ledger`}</h5>
    {ledger.isLoading ? <LogoLoader label={t`Loading the hours ledger…`} size={48} className="min-h-16 py-3" /> : null}
    {ledger.isError ? <ErrorBlock error={ledger.error} resource={t`the hours ledger`} onRetry={() => { void ledger.refetch(); }} /> : null}
    {ledger.data ? <OrganizationHoursLedgerTable rows={ledger.data.results} showActor /> : null}
    {ledger.data ? <PagePager page={page} setPage={setPage} count={ledger.data.count} next={ledger.data.next} /> : null}
  </section>;
}
