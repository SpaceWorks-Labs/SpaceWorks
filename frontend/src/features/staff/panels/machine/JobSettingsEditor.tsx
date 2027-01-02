import { t } from "@lingui/core/macro";
import { useId } from "react";

import { fileGroups } from "./jobLabels";
import { errorCode, useJobSettings, useSaveJobSettings, type JobSettings } from "./machineJobsApi";
import { UnitLimitNote, useUnitLimited } from "../../units/unitLimit";
import { ChangedElsewhereNote } from "../../../../components/ui/ChangedElsewhereNote";
import { groupedChanges } from "../../../../lib/groupedChanges";
import { useServerDraft } from "../../../../lib/useServerDraft";
import { amountProblem, typedAmount } from "../../../../lib/decimalAmount";
import { currencyExponent } from "../../../../lib/money";
import { readTypedAmount } from "../../../../lib/typedNumber";
import { useSpaceCurrency } from "../../../../lib/useSpaceCurrency";
import { OptionalNumberInput } from "../../../../components/ui/NumberInput";
import { useStaffChargesOn } from "../../useStaffChargesOn";
import { useReportUnsaved } from "./typeWizard/unsavedStep";
import { ErrorBlock } from "../../../../components/ui/ErrorBlock";
import { LogoLoader } from "../../../../components/LogoLoader";
import { BoxArt } from "../../../../components/BoxSpinner";
import { LiveStatus } from "../../../../components/ui/LiveStatus";

const READ_ONLY = (): Record<string, string> => ({
  setting_not_delegated: t`Only the Space Manager, or a manager they have handed these settings to, can change them.`,
  setting_locked: t`The Space Manager has locked these settings, so only they can change them.`,
});
/** One rule: when a quote is needed (screens-04-r5 F1). */
const QUOTE = [["quote_mode", "quote_above_amount"]] as const;

/** Per-type job settings (#140/#142): intake, quotes, payment timing, failure charging, limits and accepted files. */
export function JobSettingsEditor({ makerspaceId, machineTypeId, visible = true }: { makerspaceId: number; machineTypeId: number; visible?: boolean }) {
  const id = useId();
  const query = useJobSettings(makerspaceId, machineTypeId, visible);
  const save = useSaveJobSettings(makerspaceId, machineTypeId);
  const { value: draft, loaded, set: setDraft, reset, saved, changedElsewhere } = useServerDraft<JobSettings | undefined>(query.data, QUOTE);
  const chargesOn = useStaffChargesOn("machines", makerspaceId); // #184: free machine jobs have no money settings
  useReportUnsaved(Boolean(draft && query.data) && JSON.stringify(draft) !== JSON.stringify(query.data));
  const unitLimited = useUnitLimited(makerspaceId, visible);
  const currency = useSpaceCurrency(makerspaceId, visible && chargesOn && draft?.quote_mode === "above").currency;
  if (!visible) return null;
  const lockCode = [errorCode(save.error), errorCode(query.error)].find(code => code && READ_ONLY()[code]);
  const readOnly = !!lockCode || unitLimited;
  const set = (patch: Partial<JobSettings>) => { save.reset(); setDraft(current => current ? { ...current, ...patch } : current); };
  // "1.000" is never taken as 1.00, and "above an amount" needs the amount: empty was read as 0, a quote for every
  // priced job (line-web-04b r6 F2). An untouched rule does not stop a change to the other settings.
  const stored = loaded?.quote_above_amount ?? null, typedQuote = draft?.quote_above_amount ?? null;
  const quoteAbove = typedQuote === stored && stored !== null ? stored : null;
  const quoteRead = readTypedAmount(typedQuote ?? "", currency, stored);
  const quoteTouched = draft?.quote_mode !== loaded?.quote_mode || typedQuote !== stored;
  const quoteProblem = draft?.quote_mode !== "above" || !chargesOn || !quoteTouched || quoteAbove !== null ? undefined
    : quoteRead.state === "empty" ? t`Enter the amount above which a job needs a quote.`
    : quoteRead.state === "unreadable" || quoteRead.value < 0 ? amountProblem(currency) : undefined;
  const ready = (from: JobSettings): JobSettings => from.quote_mode !== "above" ? { ...from, quote_above_amount: stored }
    : { ...from, quote_above_amount: quoteAbove ?? (quoteRead.state === "number" ? quoteRead.exact : null) };
  // The hint sits outside the label so the control's accessible name stays the short label.
  const field = (label: string, control: React.ReactNode, hint?: React.ReactNode) => <div className="grid content-start gap-1">
    <label className="grid gap-1 text-sm">{label}{control}</label>
    {hint ? <p className="text-xs text-muted">{hint}</p> : null}</div>;
  return <section className="rounded-xl border border-line bg-panel p-3" aria-labelledby={`${id}-title`}>
    <h3 id={`${id}-title`} className="title-panel">{t`Job requests`}</h3>
    <p className="my-2 text-sm text-muted">{t`How members send jobs to this machine type, how they are priced, and what a failed job costs.`}</p>
    {lockCode ? <LiveStatus className="mb-2 rounded-md border border-line bg-surface p-3 text-sm">{READ_ONLY()[lockCode]}</LiveStatus> : null}
    {unitLimited ? <UnitLimitNote /> : null}
    {query.isLoading ? <LogoLoader label={t`Loading job settings…`} size={48} className="min-h-16 py-3" /> : null}
    {draft ? <form className="grid gap-3" onSubmit={event => { event.preventDefault(); if (!loaded || quoteProblem) return;
      // A refused save shows the stored values read-only, never the edit the server would not take.
      save.mutate(() => groupedChanges(ready(draft), loaded, QUOTE, async () => (await query.refetch({ throwOnError: true })).data!), { onSuccess: answer => saved(draft, answer), onError: error => { if (READ_ONLY()[errorCode(error) ?? ""]) reset(); } }); }}>
      <fieldset className="grid gap-3 sm:grid-cols-2" disabled={readOnly || save.isPending}>
        <label className="flex min-h-11 items-center gap-2 text-sm sm:col-span-2"><input type="checkbox" checked={draft.accepts_job_requests}
          onChange={event => set({ accepts_job_requests: event.target.checked })} />{t`Members can send job requests for this type`}</label>
        {!chargesOn ? <p className="text-sm text-muted sm:col-span-2">{t`Machine charges are off in this space, so jobs are free: no quote, no payment and no failure charge. The stored money settings come back when charges are turned on.`}</p> : null}
        {chargesOn ? <>{field(t`Quotes`, <select className="desk-input" value={draft.quote_mode} onChange={event => set({ quote_mode: event.target.value as JobSettings["quote_mode"] })}>
          <option value="auto">{t`When the job has a price`}</option><option value="always">{t`Always`}</option><option value="above">{t`Above an amount`}</option><option value="off">{t`Never`}</option>
        </select>, t`A quote is a price the member approves before the job joins the queue.`)}
        {draft.quote_mode === "above" ? field(t`Quote above this amount`, <input className="desk-input" inputMode="decimal" value={quoteAbove !== null && currency ? typedAmount(quoteAbove, currencyExponent(currency)) : typedQuote ?? ""}
          aria-invalid={quoteProblem ? true : undefined} aria-describedby={quoteProblem ? `${id}-quote` : undefined}
          onChange={event => set({ quote_above_amount: event.target.value || null })} />, quoteProblem ? <span id={`${id}-quote`} className="text-danger">{quoteProblem}</span> : undefined) : null}
        {field(t`When members pay`, <select className="desk-input" value={draft.payment_timing} onChange={event => set({ payment_timing: event.target.value as JobSettings["payment_timing"] })}>
          <option value="completion">{t`When the job is done`}</option><option value="prepay">{t`Before the job joins the queue`}</option></select>)}
        {field(t`If a job fails through the member’s fault`, <select className="desk-input" value={draft.member_fault_charge}
          onChange={event => set({ member_fault_charge: event.target.value as JobSettings["member_fault_charge"] })}>
          <option value="none">{t`Charge nothing`}</option><option value="material_only">{t`Charge the material used`}</option><option value="full">{t`Charge the full job`}</option>
        </select>, t`A failure the space or machine caused is always free and goes back to the front of the queue.`)}</> : null}
        {field(t`Open jobs per member`, <OptionalNumberInput min={1} value={draft.max_open_jobs ?? null} onChange={value => set({ max_open_jobs: value })} />, t`Blank for no limit.`)}
        {field(t`Longest job (minutes)`, <OptionalNumberInput min={1} value={draft.max_job_minutes ?? null} onChange={value => set({ max_job_minutes: value })} />, t`Longer jobs need a staff override. Blank for no limit.`)}
        {field(t`Runs without staff present`, <select className="desk-input" value={draft.runs_unattended === null ? "" : draft.runs_unattended ? "yes" : "no"}
          onChange={event => set({ runs_unattended: event.target.value === "" ? null : event.target.value === "yes" })}>
          <option value="">{t`Default for this type`}</option><option value="yes">{t`Yes`}</option><option value="no">{t`No`}</option></select>)}
        <fieldset className="grid gap-1 sm:col-span-2"><legend className="text-sm">{t`Accepted files`}</legend>
          <p className="text-xs text-muted">{t`None ticked uses this type’s usual formats.`}</p>
          <div className="grid gap-1 sm:grid-cols-2">{fileGroups().map(([value, label]) => <label key={value} className="flex min-h-11 items-center gap-2 text-sm">
            <input type="checkbox" checked={draft.file_groups.includes(value)} onChange={event => set({ file_groups: event.target.checked
              ? [...draft.file_groups, value] : draft.file_groups.filter(group => group !== value) })} />{label}</label>)}</div>
        </fieldset>
      </fieldset>
      <ChangedElsewhereNote show={changedElsewhere && !save.isPending} />
      {!readOnly ? <button className="desk-button-primary w-fit" disabled={save.isPending}>{save.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Save job settings`}</button> : null}
      {save.isSuccess ? <LiveStatus className="text-sm">{t`Job settings saved.`}</LiveStatus> : null}
    </form> : null}
    {query.error && !READ_ONLY()[errorCode(query.error) ?? ""] ? <ErrorBlock error={query.error} onRetry={() => { void query.refetch(); }} /> : null}
    {save.error && !READ_ONLY()[errorCode(save.error) ?? ""] ? <p className="text-sm text-danger" role="alert">{save.error.message}</p> : null}
  </section>;
}
