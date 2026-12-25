import { ph, plural, t } from "@lingui/core/macro";
import { useState } from "react";
import { ActionControl, ErrorBlock, ErrorText } from "../../../components/ui";
import { StructuredApiError } from "../../../lib/api";
import { commandErrorText } from "../../events/programmeCommandErrors";
import { useAllEventStaffGrants } from "../eventStaffGrantsApi";
import { SpaceMemberPicker } from "../eventPickers";
import { toast } from "../../../components/ui/toastStore";
import { useStaffCommand, useStaffQuery, type Plan, type ProgressRow, type Stage } from "./api";
import { LiveStatus } from "../../../components/ui/LiveStatus";

/**
 * One stage's reviewer panel, its seeded assignment and its progress. The preview writes
 * nothing; "Apply" sends the preview's seed and fingerprint, and the server refuses when the
 * applications or the panel changed since, so staff always apply exactly what they saw.
 */
export function StagePlanner({ eventId, stage }: { eventId: number; stage: Stage }) {
  const grants = useAllEventStaffGrants({ kind: "event", id: eventId });
  const command = useStaffCommand<Stage>(eventId);
  const planner = useStaffCommand<Plan>(eventId);
  const progress = useStaffQuery<ProgressRow[]>(eventId, `/application-stages/${stage.id}/progress/`);
  const [chosen, setChosen] = useState<number[]>(stage.panel.map(row => row.reviewer_id));
  const [added, setAdded] = useState<ReadonlyMap<number, string>>(new Map()), [seed, setSeed] = useState(stage.assignment_seed);
  const [strategy, setStrategy] = useState(stage.assignment_strategy), [plan, setPlan] = useState<Plan | null>(null);
  const [advancing, setAdvancing] = useState<number[]>([]);
  const decisions = useStaffCommand<{ id: number; version: number }>(eventId);
  // A batch that was staged but not released still holds these applications, so staging them again is refused: only the release is repeated.
  const [staged, setStaged] = useState<{ id: number; version: number; count: number } | null>(null);
  const release = (batch: { id: number; version: number; count: number }) => decisions.mutate({ suffix: "/application-decisions/release/", idempotent: true,
    body: { expected_version: batch.version, batch_id: batch.id } }, { onSuccess: () => { setStaged(null); setAdvancing([]);
    toast(plural(ph({ count: batch.count }), { one: "# application moved to the next stage.", other: "# applications moved to the next stage." })); } });
  const advance = () => staged ? release(staged) : decisions.mutate({ suffix: "/application-decisions/stage/", idempotent: true, body: {
    expected_version: 0, decisions: (progress.data ?? []).filter(row => advancing.includes(row.application_id)).map(row => ({
      application_id: row.application_id, expected_version: row.version, outcome: "advance", reason_code: "stage_review",
      stage_id: stage.id })) } }, { onSuccess: batch => {
      const next = { id: batch.id, version: batch.version, count: advancing.length };
      setStaged(next); release(next); } });
  const moving = staged?.count ?? advancing.length;
  const people = new Map<number, string>(stage.panel.map(row => [row.reviewer_id, row.label]));
  (grants.data ?? []).forEach(row => { if (!people.has(row.user)) people.set(row.user, row.user_name || t`Event team member ${ph({ user: row.user })}`); });
  chosen.forEach(id => { if (!people.has(id)) people.set(id, added.get(id) ?? t`Reviewer ${id}`); });
  const toggle = (id: number, on: boolean) => setChosen(on ? [...chosen, id] : chosen.filter(value => value !== id));
  const panelPath = `/application-stages/${stage.id}/panel/`;
  const savePanel = () => command.mutate({ suffix: panelPath, method: "PUT", idempotent: true,
    body: { expected_version: stage.version, reviewer_ids: chosen } }, { onSuccess: () => setPlan(null) });
  const preview = () => planner.mutate({ suffix: `/application-stages/${stage.id}/assignment-preview/`,
    body: { strategy, ...(seed ? { seed } : {}) } }, { onSuccess: result => { setPlan(result); setSeed(result.seed); } });
  const apply = () => plan && command.mutate({ suffix: `/application-stages/${stage.id}/assignment-apply/`, idempotent: true,
    body: { expected_version: 0, seed: plan.seed, strategy: plan.strategy, fingerprint: plan.fingerprint } },
  { onSuccess: () => setPlan(null), onError: error => {
    if (error instanceof StructuredApiError && error.code === "plan_changed") setPlan(null);
  } });
  const error = command.error ?? planner.error ?? decisions.error;
  const panelUnavailable = command.variables?.suffix === panelPath && command.error instanceof StructuredApiError
    && command.error.status === 404 && command.error.code === "not_found";
  return <div className="grid gap-4 border-t border-line pt-3">
    {error ? <ErrorText message={panelUnavailable
      ? t`The panel could not be saved. Check that each reviewer has an active account with access to this makerspace.`
      : commandErrorText(error)} /> : null}
    <fieldset className="grid gap-2">
      <legend className="text-sm font-semibold text-ink">{t`Reviewer panel`}</legend>
      <p className="text-sm text-muted">{t`Panel members see only this stage's review workspace and their own assignments.`}</p>
      {[...people].map(([id, label]) => <label key={id} className="flex min-h-11 items-center gap-3 text-sm text-ink">
        <input type="checkbox" checked={chosen.includes(id)} onChange={e => toggle(id, e.target.checked)} />{label}</label>)}
      {grants.data ? people.size ? null : <p className="text-sm text-muted">{t`Nobody is on the event team yet. Add a reviewer here.`}</p>
        : grants.error ? <ErrorBlock error={grants.error} resource={t`The event team`} onRetry={() => void grants.refetch()} />
        : <p className="text-sm text-muted">{t`The list of reviewers is not loaded yet.`}</p>}
      <div className="flex flex-wrap items-end gap-2">
        <SpaceMemberPicker eventId={eventId} label={t`Add a reviewer`} value={null} onChange={person => { if (!person) return;
          setAdded(new Map([...added, [person.id, person.label]])); if (!chosen.includes(person.id)) setChosen([...chosen, person.id]); }} />
        <button type="button" className="desk-button" disabled={command.isPending} onClick={savePanel}>{t`Save panel`}</button>
      </div>
    </fieldset>
    <div className="grid gap-2">
      <p className="text-sm font-semibold text-ink">{t`Assign reviewers`}</p>
      <div className="flex flex-wrap items-end gap-2">
        <label className="grid gap-1 text-sm text-ink">{t`Strategy`}<select className="desk-input" value={strategy} onChange={e => setStrategy(e.target.value as Stage["assignment_strategy"])}>
            <option value="balanced">{t`Balanced workload`}</option><option value="random">{t`Random`}</option></select></label>
        <label className="grid gap-1 text-sm text-ink">{t`Seed (kept, so the plan can be reproduced)`}<input className="desk-input" value={seed} maxLength={64} onChange={e => setSeed(e.target.value.replace(/[^A-Za-z0-9_-]/g, ""))} /></label>
        <button type="button" className="desk-button" disabled={planner.isPending} onClick={preview}>{t`Preview`}</button>
      </div>
      {plan ? <LiveStatus as="div" className="grid gap-2">
        <p className="text-sm text-ink">{t`New assignments: ${ph({ pairsCount: plan.pairs.length })}. Applications: ${ph({ applications: plan.applications })}.`}{plan.deficits.length ? ` ${plural(ph({ deficitsCount: plan.deficits.length }), {
          one: "# application is still short of reviewers.", other: "# applications are still short of reviewers." })}` : ""}</p>
        <ActionControl className="justify-self-start" action={{ label: t`Apply this plan`, disabled: command.isPending || !plan.pairs.length, onClick: () => { apply(); },
          confirm: { title: t`Apply this plan?`, message: t`The reviewers get these applications to review.`, confirmLabel: t`Apply plan` } }} />
      </LiveStatus> : null}
    </div>
    <div className="grid gap-1">
      <p className="text-sm font-semibold text-ink">{t`Progress`}</p>
      <ErrorBlock error={progress.error} onRetry={() => void progress.refetch()} />
      {progress.data?.length === 0 ? <p className="text-sm text-muted">{t`No applications are waiting in this stage.`}</p> : null}
      <ul className="grid gap-1">{progress.data?.map(row => <li key={row.application_id} className="flex flex-wrap justify-between gap-2 text-sm text-ink">
        <label className="flex min-h-11 items-center gap-3"><input type="checkbox" checked={advancing.includes(row.application_id)}
          onChange={e => setAdvancing(e.target.checked ? [...advancing, row.application_id]
            : advancing.filter(id => id !== row.application_id))} />{row.alias}</label>
        <span className="text-muted">{row.average !== null ? t`${ph({ reviews: row.reviews })} of ${ph({ needed: row.needed })} reviews · average ${ph({ average: row.average })}`
          : t`${ph({ reviews: row.reviews })} of ${ph({ needed: row.needed })} reviews`}</span></li>)}</ul>
      {staged && decisions.error ? <p className="text-sm text-warn-ink">{t`These applications are ready to move, but the last step failed. Try it again.`}</p> : null}
      <ActionControl className="justify-self-start" action={{ label: staged ? t`Finish moving them` : t`Advance selected to the next stage`, disabled: !moving || decisions.isPending, onClick: advance,
        confirm: { title: plural(ph({ moving }), { one: "Move # application to the next stage?", other: "Move # applications to the next stage?" }),
          message: t`This happens at once and applicants can see it. It cannot be taken back here.`, confirmLabel: t`Move to the next stage` } }} />
    </div>
  </div>;
}
