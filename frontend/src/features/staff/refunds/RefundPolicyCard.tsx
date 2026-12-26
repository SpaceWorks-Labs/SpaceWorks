import { ph, plural, t } from "@lingui/core/macro";
import { useState } from "react";

import { Card, ConfirmDialog, Field, StatusPill } from "../../../components/ui";
import { amountProblem, enteredAmount, typedAmount } from "../../../lib/decimalAmount";
import { typedNumberOrNaN } from "../../../lib/typedNumber";
import { currencyExponent } from "../../../lib/money";
import { formatMoney } from "../paymentsApi";
import { caseErrorMessage, formatWindow, type PolicyBody, type RefundPolicy } from "./refundsApi";
import { BoxArt } from "../../../components/BoxSpinner";
import { useUnsavedWork } from "../../../lib/unsavedWork";

const HOURS = 60;
// A space with no policy yet starts from a common shape. Nothing is saved until Save.
const TIMED_START = { full_before_minutes: 2880, partial_before_minutes: 1440, partial_percent: 50,
  full_within_days: 0, partial_mode: "percent" as const, cancellation_fee: "0.00" };
const TERM_START = { full_before_minutes: 0, partial_before_minutes: 0, partial_percent: 50,
  full_within_days: 14, partial_mode: "pro_rata" as const, cancellation_fee: "0.00" };

/** Validate and shape the form; membership terms are measured in days from their start. */
export function policyBody(membership: boolean, form: Record<"full" | "partial" | "percent" | "days" | "fee", string>,
  mode: "percent" | "pro_rata", currency = "usd", storedFee?: string): [PolicyBody | null, string | null] {
  const whole = (value: string) => typedNumberOrNaN(value);
  // A saved window need not be a whole number of hours (90 minutes shows as 1.5), so it can be saved again as it is.
  const hours = (value: string) => typedNumberOrNaN(value, 3);
  // r4 F4 (decision 2326): an emptied fee is refused like every other box here, never saved as no fee.
  if (!form.fee.trim()) return [null, t`Enter a cancellation fee. Use 0 for none.`];
  const fee = enteredAmount(form.fee, storedFee, currencyExponent(currency));
  const body: PolicyBody = {
    full_before_minutes: membership ? 0 : Math.round(hours(form.full) * HOURS),
    partial_before_minutes: membership ? 0 : Math.round(hours(form.partial) * HOURS),
    full_within_days: membership ? whole(form.days) : 0, partial_mode: membership ? mode : "percent",
    partial_percent: membership && mode === "pro_rata" ? 0 : whole(form.percent), cancellation_fee: fee ?? "",
  };
  const numbers = [body.full_before_minutes, body.partial_before_minutes, body.full_within_days, body.partial_percent];
  if (numbers.some((value) => value === undefined || !Number.isFinite(value) || value < 0)) return [null, t`Use numbers of 0 or more, without a thousands separator. Days and percentages must be whole.`];
  if ((body.partial_before_minutes ?? 0) > (body.full_before_minutes ?? 0)) {
    return [null, t`The partial window must end before the full-refund window starts.`];
  }
  if ((body.partial_percent ?? 0) > 100) return [null, t`A percentage cannot be more than 100.`];
  if (fee === null) return [null, amountProblem(currency)];
  return [body, null];
}

export function RefundPolicyCard({ title, policy, canEdit, saving, removing, saveError, onSave, onStart, onRemove, startEditing = false, onCancel }: {
  title: string; policy: RefundPolicy; canEdit: boolean; saving: boolean; removing: boolean; saveError: unknown;
  onSave: (body: PolicyBody, done: () => void) => void;
  /** Editing or removing starts: a refusal of the attempt before it is no longer true. */
  onStart?: () => void; onRemove?: () => void; startEditing?: boolean; onCancel?: () => void;
}) {
  const membership = policy.area === "membership";
  const start = policy.configured ? policy : membership ? TERM_START : TIMED_START;
  const [editing, setEditing] = useState(startEditing);
  const asHours = (minutes?: number) => typedAmount(String(Number(((minutes ?? 0) / HOURS).toFixed(3))));
  const fromPolicy = () => ({
    full: asHours(start.full_before_minutes), partial: asHours(start.partial_before_minutes),
    percent: String(start.partial_percent ?? 0), days: String(start.full_within_days ?? 0), fee: typedAmount(start.cancellation_fee ?? "0.00", currencyExponent(policy.currency ?? "usd")),
  });
  const [form, setForm] = useState(fromPolicy);
  const [mode, setMode] = useState<"percent" | "pro_rata">(start.partial_mode ?? "percent");
  useUnsavedWork(editing && JSON.stringify([form, mode]) !== JSON.stringify([fromPolicy(), start.partial_mode ?? "percent"]));
  const [problem, setProblem] = useState<string | null>(null);
  const [confirmRemove, setConfirmRemove] = useState(false);
  // Every opening starts from what is saved; figures someone abandoned with Cancel must not look saved.
  const edit = () => { onStart?.(); setForm(fromPolicy()); setMode(start.partial_mode ?? "percent"); setProblem(null); setEditing(true); };
  const input = (key: keyof typeof form, label: string, inputMode: "numeric" | "decimal" = "numeric") =>
    <Field label={label}><input className="desk-input" inputMode={inputMode} value={form[key]}
      onChange={(event) => setForm({ ...form, [key]: event.target.value })} /></Field>;
  const submit = () => {
    const [body, found] = policyBody(membership, form, mode, policy.currency, start.cancellation_fee);
    setProblem(found);
    if (body) onSave(body, () => setEditing(false));
  };
  const error = problem ?? (saveError ? caseErrorMessage(saveError) : null);
  return <Card>
    <div className="grid gap-3">
      <div className="flex items-center justify-between gap-2">
        <h3 className="title-section">{title}</h3>
        <StatusPill label={policy.configured ? t`Policy set` : t`Staff decide`} tone={policy.configured ? "success" : "neutral"} />
      </div>
      {editing ? <form className="grid gap-3" onSubmit={(event) => { event.preventDefault(); submit(); }}>
        {membership ? <>
          {input("days", t`Full refund if cancelled within (days of the term start)`)}
          <Field label={t`After that, until the term ends`}>
            <select className="desk-input" value={mode} onChange={(event) => setMode(event.target.value as "percent" | "pro_rata")}>
              <option value="pro_rata">{t`Refund the unused part of the term`}</option>
              <option value="percent">{t`Refund a fixed percentage`}</option>
            </select>
          </Field>
          {mode === "percent" ? input("percent", t`Partial refund (%)`) : null}
        </> : <>
          {input("full", t`Full refund if cancelled at least (hours before)`, "decimal")}
          {input("partial", t`Partial refund if cancelled at least (hours before)`, "decimal")}
          {input("percent", t`Partial refund (%)`)}
        </>}
        {input("fee", t`Cancellation fee kept (${ph({ policyCurrency: policy.currency.toUpperCase() })})`, "decimal")}
        <div className="flex flex-wrap gap-2">
          <button className="desk-button-brand" type="submit" disabled={saving}>{saving ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Save policy`}</button>
          <button className="desk-button" type="button" onClick={() => { setEditing(false); setProblem(null); onCancel?.(); }}>{t`Cancel`}</button>
        </div>
      </form> : <PolicySummary policy={policy} />}
      {error ? <p className="text-sm text-danger" role="alert">{error}</p> : null}
      {canEdit && !editing ? <div className="flex flex-wrap gap-2">
        <button className="desk-button" type="button" onClick={edit}>{policy.configured ? t`Edit policy` : t`Set a policy`}</button>
        {policy.configured && onRemove ? <button className="desk-button" type="button" disabled={removing} onClick={() => { onStart?.(); setProblem(null); setConfirmRemove(true); }}>{t`Remove`}</button> : null}
        <ConfirmDialog open={confirmRemove} tone="danger" pending={removing} title={t`Remove this refund policy?`} confirmLabel={t`Remove policy`}
          message={policy.area === "events"
            ? t`If someone cancels their own place, nothing is owed unless you approve a request. If staff take a paid place away, you decide on the full remaining amount. Refunds already decided are not changed.`
            : t`Cancellations will owe nothing automatically; staff decide each refund instead. Refunds already decided are not changed.`}
          onCancel={() => setConfirmRemove(false)} onConfirm={() => { setConfirmRemove(false); onRemove?.(); }} />
      </div> : null}
    </div>
  </Card>;
}

function PolicySummary({ policy }: { policy: RefundPolicy }) {
  if (!policy.configured) return <p className="text-sm text-muted">{{
    events: t`No automatic refund. If staff take a paid place away or the event is cancelled, you approve or decline the full remaining amount. If a person cancels their own place, nothing is owed unless you approve their request.`,
    bookings: t`No automatic refund. When a paid booking is cancelled, nothing is owed unless you approve a member's request.`,
    membership: t`No automatic refund. When a paid membership term is cancelled, nothing is owed unless you approve a member's request.`,
  }[policy.area]}</p>;
  const amount = formatMoney(policy.cancellation_fee ?? "0", policy.currency);
  const keepsFee = Number(policy.cancellation_fee ?? 0) > 0;
  if (policy.area === "membership") {
    const days = policy.full_within_days ?? 0;
    return <ul className="grid gap-1 text-sm text-muted">
      <li><span className="text-ink">{t`Full refund`}</span> {days > 0 ? plural(days, { one: "within # day of the term start", other: "within # days of the term start" }) : t`before the term starts`}</li>
      <li><span className="text-ink">{policy.partial_mode === "pro_rata" ? t`The unused part of the term` : t`${ph({ partialPercent: String(policy.partial_percent) })}% refund`}</span> {t` after that, until the term ends`}</li>
      <li>{keepsFee ? t`After the term ends: no refund. A ${amount} fee is kept.` : t`After the term ends: no refund.`}</li>
    </ul>;
  }
  return <ul className="grid gap-1 text-sm text-muted">
    <li><span className="text-ink">{t`Full refund`}</span> {formatWindow(policy.full_before_minutes ?? 0)}</li>
    <li><span className="text-ink">{t`${ph({ partialPercent: String(policy.partial_percent ?? 0) })}% refund`}</span> {formatWindow(policy.partial_before_minutes ?? 0)}</li>
    <li>{keepsFee ? t`Later than that: no refund. A ${amount} fee is kept.` : t`Later than that: no refund.`}</li>
    {policy.area === "events" ? <li>{t`An event the space cancels is always refunded in full.`}</li> : null}
  </ul>;
}
