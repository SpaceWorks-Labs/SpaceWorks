import { ph, plural, t } from "@lingui/core/macro";
import { useId, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ConfirmDialog, ErrorBlock, Field } from "../../../components/ui";
import { StructuredApiError, staffRequest } from "../../../lib/api";
import { usePlans } from "./plansApi";
import { healthKey, type HealthCard } from "./spacesApi";
import { BoxArt } from "../../../components/BoxSpinner";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { boxText, typedNumberOrNaN } from "../../../lib/typedNumber";

const LIMIT = 50;

/**
 * Decision 248 (C1b): give up to 50 HOSTED spaces on this page the same plan at once. Own spaces have no
 * plan (decision 236), so they are not offered. All-or-nothing: on a 409 the server names the space it
 * refused and nothing changes.
 */
export function BulkPlanAssign({ cards }: { cards: HealthCard[] }) {
  const client = useQueryClient();
  const hosted = cards.filter(card => card.hosted === true || card.hosting_type === "hosted");
  const plans = usePlans(hosted.length > 0);
  const [open, setOpen] = useState(false);
  const [picked, setPicked] = useState<number[]>([]);
  const [planId, setPlanId] = useState("");
  const [trial, setTrial] = useState("");
  const [confirming, setConfirming] = useState(false);
  const blockedId = useId();
  const selected = picked.filter(id => hosted.some(card => card.id === id));
  // r4 F3 (decision 2326): text the browser could not read is NaN and refused, never "use the plan's own trial".
  const trialDays = trial.trim() === "" ? undefined : typedNumberOrNaN(trial, 0, "en-US");
  const assign = useMutation({
    mutationFn: () => staffRequest<{ assigned: number; makerspace_ids: number[] }>("/admin/platform/spaces/plan-bulk", { method: "POST",
      body: JSON.stringify({ makerspace_ids: selected, plan_id: Number(planId), ...(trialDays === undefined ? {} : { trial_days: trialDays }) }) }, "platform"),
    onSuccess: () => { setPicked([]); void client.invalidateQueries({ queryKey: healthKey }); void client.invalidateQueries({ queryKey: ["platform-space-plan"] });
      // Each plan's space count on the Plans list changes too (UX-D).
      void client.invalidateQueries({ queryKey: ["platform-hosting-plans"] }); },
  });
  if (!hosted.length) return null;
  const error = assign.error;
  const failed = error instanceof StructuredApiError && error.status === 409 && typeof error.body.failed_id === "number"
    ? t`No plans changed. ${ph({ hostedName: hosted.find(card => card.id === error.body.failed_id)?.name ?? t`Space #${ph({ failedId: String(error.body.failed_id) })}` })} could not take this plan: ${ph({ cause: typeof error.body.cause === "string" ? error.body.cause : error.message })}`
    : error ? error.message : "";
  const validTrial = trialDays === undefined || (Number.isInteger(trialDays) && trialDays >= 0);
  const blocked = !selected.length ? t`Choose at least one space.` : !planId ? t`Choose a plan.`
    : !validTrial ? t`Trial days must be a whole number of 0 or more.` : "";
  const planName = plans.data?.find(plan => String(plan.id) === planId)?.name ?? "";
  return <div className="grid gap-2">
    <button type="button" className="desk-button min-h-11 w-fit" aria-expanded={open} onClick={() => setOpen(value => !value)}>
      {open ? t`Close plan assignment` : t`Give several hosted spaces a plan`}</button>
    {open ? <fieldset className="grid gap-3 rounded-xl border border-line bg-panel p-3">
      <legend className="title-section px-1">{t`Hosted spaces on this page`}</legend>
      <ul className="grid gap-1 sm:grid-cols-2">{hosted.slice(0, LIMIT).map(card => <li key={card.id}><label className="flex min-h-11 items-center gap-2 text-sm">
        <input type="checkbox" className="h-4 w-4" checked={selected.includes(card.id)}
          onChange={() => setPicked(current => current.includes(card.id) ? current.filter(id => id !== card.id) : [...current, card.id])} />{card.name}
      </label></li>)}</ul>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label={t`Plan`}><select className="desk-input" value={planId} onChange={event => setPlanId(event.target.value)}>
          <option value="">{t`Choose a plan`}</option>
          {(plans.data ?? []).filter(plan => plan.is_active).map(plan => <option key={plan.id} value={plan.id}>{plan.name}</option>)}
        </select></Field>
        <Field label={t`Trial days (optional)`} hint={t`Leave empty to use the plan's own trial length.`}>
          <input className="desk-input" type="number" min={0} inputMode="numeric" value={trial.replace("\u0000", "")} onChange={event => setTrial(boxText(event.target))} />
        </Field>
      </div>
      {plans.isError ? <ErrorBlock error={plans.error} resource={t`the plans`} onRetry={() => { void plans.refetch(); }} /> : null}
      {blocked ? <p id={blockedId} className="text-sm text-muted">{blocked}</p> : null}
      <button type="button" className="desk-button-primary min-h-11 w-fit" aria-describedby={blocked ? blockedId : undefined} disabled={Boolean(blocked) || assign.isPending}
        onClick={() => setConfirming(true)}>{assign.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : plural(ph({ count: selected.length }), { one: "Assign to # space", other: "Assign to # spaces" })}</button>
      {assign.isSuccess ? <LiveStatus className="text-sm text-muted">{plural(ph({ assigned: assign.data.assigned }), { one: "Plan assigned to # space.", other: "Plan assigned to # spaces." })}</LiveStatus> : null}
      {failed ? <p role="alert" className="text-sm text-danger">{failed}</p> : null}
    </fieldset> : null}
    <ConfirmDialog open={confirming} title={t`Give these spaces the plan ${ph({ planName })}?`} confirmLabel={t`Assign plan`}
      message={plural(ph({ spaceCount: selected.length }), { one: "# space changes to this plan and its limits at once.", other: "# spaces change to this plan and its limits at once." })}
      onCancel={() => setConfirming(false)} onConfirm={() => { setConfirming(false); assign.mutate(); }} />
  </div>;
}
