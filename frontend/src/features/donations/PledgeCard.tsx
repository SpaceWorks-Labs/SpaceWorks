import { formatDate } from "../../lib/format";
import { NumberTextInput } from "../../components/ui/NumberTextInput";
import { t } from "@lingui/core/macro";
import { formatMoney } from "../../lib/money";
import { useState } from "react";

import { Card, ConfirmDialog, StatusPill } from "../../components/ui";
import { INTERVAL_LABELS, giveError, type Interval, type PledgeAction, type PledgeStatus } from "./donationsApi";

const TONES = { active: "success", paused: "warn", cancelled: "neutral" } as const;

function pledgeStatusLabel(status: PledgeStatus["status"]) {
  return status === "active" ? t`Active` : status === "paused" ? t`Paused` : t`Cancelled`;
}

function pledgeTargetText({ makerspace, campaign }: PledgeStatus) {
  return campaign ? t`To ${makerspace} · ${campaign}.` : t`To ${makerspace}.`;
}

function nextReminderText(nextDueOn: PledgeStatus["next_due_on"]) {
  const due = formatDate(nextDueOn);
  return t`Next reminder to pay on ${due}.`;
}

/** One pledge with its own controls: pause, resume, change the amount or period, cancel. */
export function PledgeCard({ pledge, onAction, pending, error }: {
  pledge: PledgeStatus; onAction: (action: PledgeAction) => void; pending: boolean; error: unknown;
}) {
  const [amount, setAmount] = useState(pledge.amount);
  const [interval, setPeriod] = useState<Interval>(pledge.interval);
  const [confirmCancel, setConfirmCancel] = useState(false);
  const live = pledge.status !== "cancelled";
  // Named placeholders, one message per sentence (line-web-02-r2 F7, P3-F1).
  const pledged = formatMoney(pledge.amount, pledge.currency);
  const period = INTERVAL_LABELS[pledge.interval];
  return <Card><div className="grid gap-4">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <p className="text-lg font-semibold tabular-nums text-ink">{t`${pledged} · ${period}`}</p>
      <StatusPill label={pledgeStatusLabel(pledge.status)} tone={TONES[pledge.status]} />
    </div>
    <p className="text-sm text-muted">{pledgeTargetText(pledge)}{pledge.status === "active" ? <>{" "}{nextReminderText(pledge.next_due_on)}</> : null}</p>
    {live ? <form className="grid gap-3 sm:grid-cols-[1fr_1fr_auto] sm:items-end" aria-label={t`Change this pledge`}
      onSubmit={event => { event.preventDefault(); onAction({ action: "update", amount, interval }); }}>
      <label className="grid gap-1 text-sm font-semibold text-ink">{t`Amount`}<NumberTextInput money currency={pledge.currency} className="desk-input tabular-nums" required value={amount} onChange={text => setAmount(text)} /></label>
      <label className="grid gap-1 text-sm font-semibold text-ink">{t`How often`}<select className="desk-input" value={interval}
        onChange={event => setPeriod(event.target.value as Interval)}>
        {(Object.keys(INTERVAL_LABELS) as Interval[]).map(value => <option key={value} value={value}>{INTERVAL_LABELS[value]}</option>)}
      </select></label>
      <button type="submit" className="desk-button" disabled={pending}>{t`Save changes`}</button>
    </form> : null}
    {live ? <div className="flex flex-wrap gap-2">
      {pledge.status === "active" ? <button type="button" className="desk-button" disabled={pending}
        onClick={() => onAction({ action: "pause" })}>{t`Pause`}</button>
        : <button type="button" className="desk-button" disabled={pending} onClick={() => onAction({ action: "resume" })}>{t`Resume`}</button>}
      <button type="button" className="desk-button-danger" disabled={pending} onClick={() => setConfirmCancel(true)}>{t`Cancel pledge…`}</button>
    </div> : <p className="text-sm text-muted">{t`This pledge is cancelled. Thank you for your support.`}</p>}
    {error ? <p role="alert" className="text-sm text-danger">{giveError(error)}</p> : null}
    {/* UX-PRO M4: an in-app confirm, not window.confirm (themed, translated, works in installed apps). */}
    <ConfirmDialog open={confirmCancel} tone="danger" title={t`Cancel this pledge?`} message={t`Gifts you already made stay recorded.`}
      confirmLabel={t`Cancel pledge`} cancelLabel={t`Keep pledge`} pending={pending} onCancel={() => setConfirmCancel(false)}
      onConfirm={() => { setConfirmCancel(false); onAction({ action: "cancel" }); }} />
  </div></Card>;
}
