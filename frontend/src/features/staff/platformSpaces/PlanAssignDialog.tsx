import { formatDate } from "../../../lib/format";
import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { ErrorBlock, Field } from "../../../components/ui";
import { LogoLoader } from "../../../components/LogoLoader";
import { toast } from "../../../components/ui/toastStore";
import { ActionDialog } from "./ActionDialog";
import { useAssignPlan, usePlans, useSpacePlan } from "./plansApi";
import type { HealthCard } from "./spacesApi";
import { boxText, typedNumberOrNaN } from "../../../lib/typedNumber";

/** Assign a hosting plan (with an optional trial) or remove it; without a plan the fair-use defaults apply. */
export function PlanAssignDialog({ card, onClose }: { card: HealthCard; onClose: () => void }) {
  const plans = usePlans();
  const current = useSpacePlan(card.id);
  const assign = useAssignPlan(card.id);
  const [planId, setPlanId] = useState("");
  const [trial, setTrial] = useState("");
  const [removing, setRemoving] = useState(false);
  const chosen = planId || (current.data ? String(current.data.plan.id) : "");
  // r4 F3 (decision 2326): text the browser could not read is NaN and refused, never "keep the current trial".
  const trialDays = trial.trim() === "" ? null : typedNumberOrNaN(trial, 0, "en-US");
  const trialProblem = trialDays === null || (Number.isInteger(trialDays) && trialDays >= 0) ? undefined : t`Enter the trial days as a whole number of 0 or more, or leave it empty.`;
  // Decision 2200: the plan a space already has, with no trial length typed, is not a change to save.
  const samePlan = Boolean(current.data) && chosen === String(current.data?.plan.id);
  const unchanged = !removing && samePlan && trialDays === null;
  const canSubmit = current.isSuccess && !unchanged && (removing ? Boolean(current.data)
    : plans.isSuccess && Boolean(chosen) && (trialDays === null || (Number.isInteger(trialDays) && trialDays >= 0)));
  const done = (message: string) => { toast(message); onClose(); };
  const plan = current.isSuccess ? current.data : null;
  return <ActionDialog title={t`Plan for ${ph({ cardName: card.name })}`} confirmLabel={removing ? t`Remove plan` : t`Save plan`} tone={removing ? "danger" : "default"}
    pending={assign.isPending} error={assign.error} canSubmit={canSubmit} onCancel={onClose}
    blockedReason={current.isSuccess && unchanged ? t`Nothing has changed yet. Choose another plan or type a trial length.` : undefined}
    message={plan ? (plan.trial_ends_at ? t`Current plan: ${ph({ name: plan.plan.name })}, trial until ${ph({ trialEndsAt: formatDate(plan.trial_ends_at) })}.` : t`Current plan: ${ph({ name: plan.plan.name })}.`)
      : current.isSuccess ? t`No plan assigned: the fair-use defaults apply.` : current.isLoading ? t`Loading the current plan…` : null}
    onSubmit={() => removing ? assign.mutate(null, { onSuccess: () => done(t`Plan removed.`) })
      : assign.mutate({ plan_id: Number(chosen), trial_days: trialDays }, { onSuccess: () => done(t`Plan saved.`) })}>
    <ErrorBlock error={current.error} resource={t`the current plan`} onRetry={() => { void current.refetch(); }} />
    {!removing ? <>
      <Field label={t`Plan`}>
        <select className="desk-input" value={chosen} disabled={!plans.isSuccess || !current.isSuccess} onChange={event => setPlanId(event.target.value)}>
          <option value="">{t`Choose a plan`}</option>
          {(plans.data ?? []).filter(plan => plan.is_active || String(plan.id) === chosen).map(plan => <option key={plan.id} value={plan.id}>{plan.name}</option>)}
        </select>
      </Field>
      {plans.isLoading ? <LogoLoader label={t`Loading plans…`} size={48} className="min-h-16 py-3" /> : null}
      <ErrorBlock error={plans.error} resource={t`hosting plans`} onRetry={() => { void plans.refetch(); }} />
      <Field label={t`Trial days (optional)`} hint={samePlan ? t`Leave empty to keep the current trial as it is. A number starts a new trial from today; 0 means no trial.`
        : t`Leave empty to use the plan's own trial length. 0 means no trial.`} error={trialProblem}>
        <input className="desk-input" type="number" min={0} inputMode="numeric" value={trial.replace("\u0000", "")} onChange={event => setTrial(boxText(event.target))} />
      </Field>
    </> : <p className="text-sm text-ink">{t`The space falls back to the fair-use defaults.`}</p>}
    {plan ? <label className="flex min-h-11 items-center gap-3 text-sm text-ink">
      <input type="checkbox" checked={removing} onChange={event => setRemoving(event.target.checked)} />{t`Remove the plan instead`}</label> : null}
  </ActionDialog>;
}
