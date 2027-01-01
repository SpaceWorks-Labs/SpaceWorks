import { LogoLoader } from "../../../components/LogoLoader";
import { ph, t } from "@lingui/core/macro";
import { useState } from 'react';
import { ActionControl, ErrorBlock, Field } from '../../../components/ui';
import { useProgrammeOptions, type ProgrammeOptions } from './l21bApi';
import { useStagePlan } from '../submissionStages/api';
import { PrizeAndDepositFields } from './ProgrammeMoneyFields';
import type { Scope } from './types';
import { MemberEmailOffNote } from '../MemberEmailOffNote';
import { isRetryable } from "../../../lib/api/errors";
import { readTypedAmount } from "../../../lib/typedNumber";
import { typedAmount } from "../../../lib/decimalAmount";
import { currencyExponent } from "../../../lib/money";

const switches = () => [
  ['results_email', t`Email participants when results are announced`],
  ['submission_receipt_email', t`Email the team a receipt when a project is submitted`],
  ['finalists_email', t`Email finalists when finalists are published`],
  ['stage_reminder_email', t`Remind teams 24 hours before each submission stage deadline`],
  ['shortlist_email', t`Email teams whether they were shortlisted when a stage shortlist is published`],
] as const;

// Hack-money G2: whether a PAID entry fee opens a refund case staff decide. A pending fee is always voided.
const refundSwitches = () => [
  ['refund_on_disqualification', t`Open a refund case for a paid entry fee when a project is disqualified`],
  ['refund_on_withdrawal', t`Open a refund case for a paid entry fee when a project is withdrawn`],
  ['refund_if_not_shortlisted', t`Open a refund case for a paid entry fee when a team is not shortlisted`],
] as const;

type SwitchKey = ReturnType<typeof switches>[number][0] | ReturnType<typeof refundSwitches>[number][0] | 'show_prize_amounts';

/** Per-event hackathon emails (off for new events), refund rules, fees, prizes, deposits and the one-time results email. */
export function ProgrammeOptionsPanel({ scope, entryFees, paidTeams, deposits = false }: { scope: Scope; entryFees: boolean; paidTeams: boolean; deposits?: boolean }) {
  const { query, save, sendResults } = useProgrammeOptions(scope);
  const options = query.data; const resultVersion = options?.published_result_version;
  if (query.isLoading) return <LogoLoader label={t`Loading programme options…`} />;
  if (!options) return <ErrorBlock error={query.error} onRetry={isRetryable(query.error) ? () => void query.refetch() : undefined} />;
  const toggle = (key: SwitchKey, label: string) => <label key={key} className="flex min-h-11 items-center gap-3">
    <input type="checkbox" checked={Boolean(options[key])}
      onChange={e => save.mutate({ version: options.version, fields: { [key]: e.target.checked } })} />{label}</label>;
  return <section className="grid gap-4" aria-label={t`Programme emails and fees`}>
    <h3 className="title-section">{t`Emails and fees`}</h3>
    <ErrorBlock error={save.error || sendResults.error} />
    <fieldset className="grid gap-2" disabled={save.isPending}><legend className="font-semibold">{t`Emails`}</legend>
      {switches().map(([key, label]) => toggle(key, label))}
      <MemberEmailOffNote makerspaceId={scope.makerspaceId} family="events" />
    </fieldset>
    {entryFees || paidTeams ? <fieldset className="grid gap-2" disabled={save.isPending}><legend className="font-semibold">{t`Refund cases for entry fees`}</legend>
      <p className="text-sm text-muted">{t`A refund case is only opened; staff still approve every refund.`}</p>
      {refundSwitches().map(([key, label]) => toggle(key, label))}
    </fieldset> : null}
    {entryFees && options.entry_fee ? <EntryFeeStage scope={scope} options={options} pending={save.isPending}
      onSave={stage => save.mutate({ version: options.version, fields: { entry_fee_stage: stage } })} /> : null}
    {entryFees || paidTeams ? <FeeEditor options={options} entryFees={entryFees} paidTeams={paidTeams} pending={save.isPending}
      onSave={fields => save.mutate({ version: options.version, fields })} /> : null}
    <PrizeAndDepositFields key={options.version} options={options} deposits={deposits} pending={save.isPending}
      publicToggle={toggle('show_prize_amounts', t`Show prizes and amounts on the public event page`)}
      onSave={fields => save.mutate({ version: options.version, fields })} />
    {resultVersion ? <div className="grid gap-2"><p className="text-sm text-muted">{options.results_email_sent
      ? t`The results email has been sent for the published results.` : t`The results email has not been sent for the published results.`}</p>
      <div><ActionControl action={{ label: t`Send results email now`, disabled: options.results_email_sent, pending: sendResults.isPending, onClick: () => sendResults.mutate(resultVersion),
        confirm: { title: t`Send the results email?`, message: t`Every participant of this event gets the published results by email. It is sent once and cannot be recalled.`, confirmLabel: t`Send the email` } }} /></div></div> : null}
  </section>;
}

function FeeEditor({ options, entryFees, paidTeams, pending, onSave }: { options: ProgrammeOptions; entryFees: boolean; paidTeams: boolean;
  pending: boolean; onSave: (fields: Record<string, unknown>) => void }) {
  // r5 F3: a stored fee is shown as this language types it ("1,255" dinars in German), so an untouched box is that fee.
  const shown = (stored: string | null | undefined) => stored ? typedAmount(stored, currencyExponent(options.currency)) : '';
  const [entry, setEntry] = useState(shown(options.entry_fee)); const [team, setTeam] = useState(shown(options.team_fee));
  // r4 F4 (decision 2326): an empty box is no fee (said in its hint); "12,50" is 12.50, and unclear text is refused.
  const read = (text: string, stored: string | null | undefined) => readTypedAmount(text, options.currency, stored);
  const value = (text: string, stored: string | null | undefined) => { const typed = read(text, stored); return typed.state === "number" ? typed.exact : null; };
  const problem = (text: string, stored: string | null | undefined) => { const typed = read(text, stored);
    return typed.state === "unreadable" || (typed.state === "number" && typed.value < 0) ? t`Enter an amount like 12.50, or leave it empty for no fee.` : undefined; };
  const blocked = Boolean((entryFees && problem(entry, options.entry_fee)) || (paidTeams && problem(team, options.team_fee)));
  return <fieldset className="grid gap-3" disabled={pending}><legend className="font-semibold">{t`Fees (${ph({ currency: options.currency.toUpperCase() })})`}</legend>
    {entryFees ? <Field label={t`Entry fee per project`} hint={t`The project stays a draft until this is paid or waived. Leave empty for no fee.`} error={problem(entry, options.entry_fee)}><input className="desk-input min-h-11" inputMode="decimal" value={entry} onChange={e => setEntry(e.target.value)} /></Field> : null}
    {paidTeams ? <Field label={t`Team registration price`} hint={t`One fixed price per team, paid once by the leader after the team is confirmed. Leave empty for no fee.`} error={problem(team, options.team_fee)}><input className="desk-input min-h-11" inputMode="decimal" value={team} onChange={e => setTeam(e.target.value)} /></Field> : null}
    <button type="button" className="desk-button-primary min-h-11 justify-self-start" disabled={blocked}
      onClick={() => !blocked && onSave({ ...(entryFees ? { entry_fee: value(entry, options.entry_fee) } : {}), ...(paidTeams ? { team_fee: value(team, options.team_fee) } : {}) })}>{t`Save fees`}</button>
  </fieldset>;
}

/** S17: one entry fee per project, due before this stage (the first by default). */
function EntryFeeStage({ scope, options, pending, onSave }: { scope: Scope; options: ProgrammeOptions; pending: boolean; onSave: (stage: number) => void }) {
  const stages = useStagePlan(scope.eventId).data?.stages ?? [];
  if (stages.length < 2) return null;
  return <Field label={t`Entry fee is due before`} hint={t`Earlier stages are free; the fee is still one fee per project.`}>
    <select className="desk-input min-h-11" disabled={pending} value={options.entry_fee_stage ?? 1} onChange={e => onSave(Number(e.target.value))}>
      {stages.map(stage => <option key={stage.position} value={stage.position}>{t`Stage ${ph({ position: stage.position })}: ${ph({ stageName: stage.name })}`}</option>)}</select></Field>;
}
