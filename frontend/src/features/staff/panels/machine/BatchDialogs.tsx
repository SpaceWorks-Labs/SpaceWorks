import { ph, t } from "@lingui/core/macro";
import { useState } from "react";

import type { PrinterPool } from "../../../../generated/api";
import { Modal } from "../../../../components/ui";
import type { Machine } from "../../machinesApi";
import { splitByEstimate } from "./boardOrder";
import { actionErrorHelp } from "./jobLabels";
import { errorCode, useBatchComplete, useBatchStart, type StaffJob } from "./machineJobsApi";
import { poolLabel } from "./servicePools";
import { BoxArt } from "../../../../components/BoxSpinner";
import { parseIntegerDraft } from "../../../../lib/integerDraft";
import { boxText, readTypedNumber, shownBoxText } from "../../../../lib/typedNumber";
import { useUnsavedWork } from "../../../../lib/unsavedWork";

type Plan = { estimated_minutes: string; consumable_pool_id: string; quantity: string };
const errorText = (error: Error | null) => error ? actionErrorHelp()[errorCode(error) ?? ""] ?? error.message : "";
/** A typed amount of material, up to 3 decimals: empty means none was given, unreadable text stops the save (line-web-04b r6). */
const material = (text: string) => { const read = readTypedNumber(text, 3); return read.state === "number" && read.value < 0 ? { state: "unreadable" as const } : read; };
const materialProblem = (text: string) => material(text).state === "unreadable" ? t`Enter a number.` : null;
const Problem = ({ text }: { text: string | null }) => text ? <span className="font-normal normal-case text-danger">{text}</span> : null;
const percent = (part: number, whole: number) => whole > 0 ? Math.round((part / whole) * 100) : 0;

/** Start two or more queued jobs as one machine run (`machines.batch_start`); each job keeps its own adjustable estimate. */
export function BatchStartDialog({ jobs, makerspaceId, typeId, machines, pools, unitLabel, hasPool, printer, onClose }: {
  jobs: StaffJob[]; makerspaceId: number; typeId: number; machines: Machine[]; pools: (machineId: string) => PrinterPool[];
  unitLabel: string; hasPool: boolean; printer: boolean; onClose: (done: boolean) => void;
}) {
  const start = useBatchStart(makerspaceId, typeId);
  const [machineId, setMachineId] = useState("");
  const [note, setNote] = useState("");
  useUnsavedWork(note !== "");
  const [plans, setPlans] = useState<Record<number, Plan>>(() => Object.fromEntries(jobs.map(job => [job.id,
    { estimated_minutes: String(job.estimated_minutes || job.member_estimate_minutes || 60), consumable_pool_id: "", quantity: "" }])));
  const minutesOf = (id: number) => parseIntegerDraft(plans[id].estimated_minutes, 0);
  const total = jobs.reduce((sum, job) => sum + (minutesOf(job.id).value ?? Number.NaN), 0);
  const ready = Boolean(machineId) && !Number.isNaN(total) && (!hasPool || jobs.every(job => !materialProblem(plans[job.id].quantity)));
  const update = (id: number, patch: Partial<Plan>) => setPlans(current => ({ ...current, [id]: { ...current[id], ...patch } }));
  const submit = () => start.mutate({
    job_ids: jobs.map(job => job.id), machine_id: Number(machineId), note: note.trim(),
    plans: Object.fromEntries(jobs.map(job => { const plan = plans[job.id]; const planned = material(plan.quantity); return [String(job.id), {
      estimated_minutes: minutesOf(job.id).value ?? Number.NaN,
      ...(hasPool && plan.consumable_pool_id ? { consumable_pool_id: Number(plan.consumable_pool_id) } : {}),
      ...(hasPool && planned.state === "number" ? { [printer ? "planned_grams" : "planned_quantity"]: planned.exact } : {}),
    }]; })),
  }, { onSuccess: () => onClose(true) });
  return <Modal open size="xl" title={t`Start ${ph({ jobsCount: jobs.length })} jobs as one batch`} onClose={() => onClose(false)}>
    <form className="grid gap-4" onSubmit={event => { event.preventDefault(); if (ready) submit(); }}>
      <label className="eyebrow grid gap-1">{t`Machine`}<select className="desk-input" value={machineId} onChange={event => setMachineId(event.target.value)}>
        <option value="">{t`Choose a machine`}</option>{machines.map(machine => <option key={machine.id} value={machine.id}>{machine.name}</option>)}</select></label>
      <ul className="grid gap-3" aria-label={t`Jobs in this batch`}>{jobs.map(job => { const plan = plans[job.id]; return <li key={job.id} className="grid gap-2 rounded-xl border border-line p-3 sm:grid-cols-3">
        <p className="title-section sm:col-span-3">{job.title} <span className="text-sm font-normal text-muted">{t`· ${ph({ runPercent: percent(minutesOf(job.id).value ?? Number.NaN, total) })}% of the run`}</span></p>
        <label className="eyebrow grid gap-1">{t`Estimated minutes`}<input className="desk-input" type="number" inputMode="numeric" min={0} step={1} required value={shownBoxText(plan.estimated_minutes)} onChange={event => update(job.id, { estimated_minutes: boxText(event.target) })} /><Problem text={minutesOf(job.id).error} /></label>
        {hasPool ? <><label className="eyebrow grid gap-1">{t`Pool`}<select className="desk-input" value={plan.consumable_pool_id} onChange={event => update(job.id, { consumable_pool_id: event.target.value })}>
          <option value="">{t`No pool`}</option>{pools(machineId).map(pool => <option key={pool.id} value={pool.id}>{poolLabel(pool)}</option>)}</select></label>
          <label className="eyebrow grid gap-1">{t`Planned ${unitLabel}`}<input className="desk-input" inputMode="decimal" value={plan.quantity} onChange={event => update(job.id, { quantity: event.target.value })} /><Problem text={materialProblem(plan.quantity)} /></label></> : null}
      </li>; })}</ul>
      {Number.isNaN(total) ? null : <p className="text-sm text-muted">{t`Estimated run: ${total} min in all. Each job keeps its own estimate, material and charge.`}</p>}
      <label className="eyebrow grid gap-1">{t`Note (optional)`}<input className="desk-input" maxLength={200} value={note} onChange={event => setNote(event.target.value)} /></label>
      {start.error ? <p role="alert" className="text-sm text-danger">{errorText(start.error)}</p> : null}
      <div className="flex flex-wrap justify-end gap-2 border-t border-line pt-3">
        <button type="button" className="desk-button-ghost" onClick={() => onClose(false)}>{t`Cancel`}</button>
        <button type="submit" className="desk-button-primary" disabled={!ready || start.isPending}>{start.isPending ? <><BoxArt size={16} mono />{t`Starting…`}</> : t`Start batch`}</button>
      </div>
    </form>
  </Modal>;
}

/** Finish a batch run: one total for time and material, split across the jobs by their estimate share unless adjusted. */
export function BatchCompleteDialog({ batchId, jobs, makerspaceId, typeId, unitLabel, hasPool, onClose }: {
  batchId: number; jobs: StaffJob[]; makerspaceId: number; typeId: number; unitLabel: string; hasPool: boolean; onClose: () => void;
}) {
  const complete = useBatchComplete(makerspaceId, typeId);
  const [minutes, setMinutes] = useState(String(jobs.reduce((sum, job) => sum + (job.estimated_minutes || 0), 0)));
  const [quantity, setQuantity] = useState("");
  const [pickup, setPickup] = useState("");
  useUnsavedWork([quantity, pickup].some(Boolean));
  const [adjust, setAdjust] = useState(false);
  const [manual, setManual] = useState<Record<number, { minutes?: string; quantity?: string }>>({});
  const spent = parseIntegerDraft(minutes, 0), used = material(quantity);
  const hasQuantity = hasPool && used.state === "number";
  const minuteSplit = splitByEstimate(jobs, spent.value ?? Number.NaN);
  const quantitySplit = splitByEstimate(jobs, used.state === "number" ? used.value : Number.NaN);
  // A share nobody touched is the computed number itself; only typed text is read.
  const share = (id: number, key: "minutes" | "quantity") => {
    const typed = manual[id]?.[key], computed = (key === "minutes" ? minuteSplit : quantitySplit)[id];
    if (typed === undefined) return { shown: Number.isNaN(computed) ? "" : String(computed), value: computed, exact: String(computed) };
    const read = key === "minutes" ? readTypedNumber(typed, 3, "en-US") : material(typed);
    return read.state === "number" && read.value >= 0 ? { shown: typed, value: read.value, exact: read.exact } : { shown: shownBoxText(typed), value: Number.NaN, exact: "" };
  };
  const shareProblem = (id: number, key: "minutes" | "quantity") => manual[id]?.[key] !== undefined && Number.isNaN(share(id, key).value) ? t`Enter a number.` : null;
  const ready = spent.value !== null && (!hasPool || used.state !== "unreadable")
    && (!adjust || jobs.every(job => !shareProblem(job.id, "minutes") && (!hasQuantity || !shareProblem(job.id, "quantity"))));
  const submit = () => complete.mutate({ batchId, body: {
    actual_minutes: spent.value ?? Number.NaN, ...(hasPool && used.state === "number" ? { actual_quantity: used.exact } : {}), pickup_location: pickup.trim(),
    ...(adjust ? { splits: { minutes: Object.fromEntries(jobs.map(job => [String(job.id), share(job.id, "minutes").value])),
      ...(hasQuantity ? { quantity: Object.fromEntries(jobs.map(job => [String(job.id), share(job.id, "quantity").exact])) } : {}) } } : {}),
  } }, { onSuccess: onClose });
  return <Modal open size="xl" title={t`Complete batch ${batchId}`} onClose={onClose}>
    <form className="grid gap-4" onSubmit={event => { event.preventDefault(); if (ready) submit(); }}>
      <div className="grid gap-3 sm:grid-cols-3">
        <label className="eyebrow grid gap-1">{t`Total minutes`}<input className="desk-input" type="number" inputMode="numeric" min={0} step={1} required value={shownBoxText(minutes)} onChange={event => setMinutes(boxText(event.target))} /><Problem text={spent.error} /></label>
        {hasPool ? <label className="eyebrow grid gap-1">{t`Total ${unitLabel} used`}<input className="desk-input" inputMode="decimal" value={quantity} onChange={event => setQuantity(event.target.value)} /><Problem text={materialProblem(quantity)} /></label> : null}
        <label className="eyebrow grid gap-1">{t`Pickup place`}<input className="desk-input" value={pickup} onChange={event => setPickup(event.target.value)} /></label>
      </div>
      <label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" checked={adjust} onChange={event => setAdjust(event.target.checked)} />{t`Adjust the split by hand`}</label>
      <ul className="grid gap-2" aria-label={t`Split per job`}>{jobs.map(job => <li key={job.id} className="grid gap-2 rounded-xl border border-line p-3 sm:grid-cols-3 sm:items-center">
        <span className="title-section">{job.title}</span>
        {adjust ? <label className="eyebrow grid gap-1">{t`Minutes`}<input className="desk-input" type="number" inputMode="decimal" min={0} step="any" required value={share(job.id, "minutes").shown}
          onChange={event => { const text = boxText(event.target); setManual(current => ({ ...current, [job.id]: { ...current[job.id], minutes: text } })); }} /><Problem text={shareProblem(job.id, "minutes")} /></label>
          : spent.value === null ? null : <span className="text-sm">{t`${ph({ minuteSplit: minuteSplit[job.id] })} min`}</span>}
        {hasQuantity ? adjust ? <label className="eyebrow grid gap-1">{unitLabel}<input className="desk-input" inputMode="decimal" value={share(job.id, "quantity").shown}
          onChange={event => { const text = event.target.value; setManual(current => ({ ...current, [job.id]: { ...current[job.id], quantity: text } })); }} /><Problem text={shareProblem(job.id, "quantity")} /></label>
          : <span className="text-sm">{quantitySplit[job.id]} {unitLabel}</span> : null}
      </li>)}</ul>
      {complete.error ? <p role="alert" className="text-sm text-danger">{errorText(complete.error)}</p> : null}
      <div className="flex flex-wrap justify-end gap-2 border-t border-line pt-3">
        <button type="button" className="desk-button-ghost" onClick={onClose}>{t`Cancel`}</button>
        <button type="submit" className="desk-button-success" disabled={!ready || complete.isPending}>{complete.isPending ? <><BoxArt size={16} mono />{t`Completing…`}</> : t`Complete batch`}</button>
      </div>
    </form>
  </Modal>;
}
