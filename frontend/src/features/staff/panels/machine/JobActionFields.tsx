import { t } from "@lingui/core/macro";
import { useId, type ReactNode } from "react";

import type { PrinterPool } from "../../../../generated/api";
import type { Machine } from "../../machinesApi";
import type { DialogAction, JobFormValues } from "./jobActionBody";
import { changeCodes, failCodes, rejectCodes } from "./jobLabels";
import { poolLabel } from "./servicePools";

type Props = {
  action: DialogAction; values: JobFormValues; set: (patch: Partial<JobFormValues>) => void;
  machines: Machine[]; pools: PrinterPool[]; unitLabel: string; hasPool: boolean; printer: boolean; showOverride: boolean;
};

/** The form body of one board action. Labels are real `<label>`s so every control has an accessible name. */
export function JobActionFields({ action, values, set, machines, pools, unitLabel, hasPool, printer, showOverride }: Props) {
  const id = useId();
  const text = (key: keyof JobFormValues, label: string, options: { numeric?: boolean; wide?: boolean; hint?: string; autoFocus?: boolean } = {}) =>
    <div className={`grid content-start gap-1 ${options.wide ? "sm:col-span-2" : ""}`}><label className="eyebrow grid gap-1">{label}
      <input className="desk-input" inputMode={options.numeric ? "decimal" : undefined} autoFocus={options.autoFocus}
        aria-describedby={options.hint ? `${id}-${key}-hint` : undefined}
        value={String(values[key])} onChange={event => set({ [key]: event.target.value })} /></label>
      {options.hint ? <p id={`${id}-${key}-hint`} className="text-xs text-muted">{options.hint}</p> : null}
    </div>;
  const select = (key: keyof JobFormValues, label: string, choices: [string, string][], empty: string) =>
    <label className="eyebrow grid gap-1">{label}<select className="desk-input" value={String(values[key])} onChange={event => set({ [key]: event.target.value })}>
      <option value="">{empty}</option>{choices.map(([value, name]) => <option key={value} value={value}>{name}</option>)}
    </select></label>;
  const machineChoices = machines.map(machine => [String(machine.id), machine.name] as [string, string]);
  const poolSelect = hasPool ? <label className="eyebrow grid gap-1">{t`Consumable pool`}<select className="desk-input" value={values.consumable_pool_id}
    onChange={event => set({ consumable_pool_id: event.target.value })}><option value="">{t`No pool`}</option>
    {pools.map(pool => <option key={pool.id} value={pool.id}>{poolLabel(pool)}</option>)}</select></label> : null;
  const quantity = (label: string) => hasPool ? text("quantity", t`${label} (${unitLabel})`, { numeric: true }) : null;
  const longText = (key: "message" | "note", label: string) => <label className="eyebrow grid gap-1 sm:col-span-2">{label}
    <textarea className="desk-input min-h-24" value={values[key]} onChange={event => set({ [key]: event.target.value })} /></label>;

  const bodies: Record<DialogAction, ReactNode> = {
    // Only printers plan an amount at Accept; the server takes no other, and Start asks for it.
    accept: <>{text("estimated_minutes", t`Estimated minutes`, { numeric: true, autoFocus: true })}{printer ? quantity(t`Planned`) : null}
      {showOverride ? <label className="flex min-h-11 items-center gap-2 text-sm sm:col-span-2"><input type="checkbox" checked={values.override_length}
        onChange={event => set({ override_length: event.target.checked })} />{t`Accept anyway, longer than this type allows`}</label> : null}</>,
    start: <>{select("machine_id", t`Machine`, machineChoices, t`Choose a machine`)}{poolSelect}
      {text("estimated_minutes", t`Estimated minutes`, { numeric: true })}{quantity(t`Planned`)}</>,
    quote: <>{text("estimated_minutes", t`Estimated minutes`, { numeric: true, autoFocus: true })}{quantity(t`Material`)}{poolSelect}
      {longText("note", t`Note to the member (optional)`)}
      <p className="text-sm text-muted sm:col-span-2">{t`The price comes from the space’s rate card. The member has 7 days to approve it.`}</p></>,
    "request-changes": <>{select("code", t`Reason`, changeCodes(), t`Choose a reason`)}{longText("message", t`Message to the member`)}</>,
    reject: <>{select("code", t`Reason`, rejectCodes(), t`Choose a reason (optional)`)}{text("reason", t`Explanation for the member`, { wide: true })}</>,
    complete: <>{text("actual_minutes", t`Actual minutes`, { numeric: true })}{quantity(t`Actual`)}
      {text("pickup_location", t`Pickup place`, { wide: true, hint: t`Where the member collects it, for example “Shelf B”.` })}</>,
    fail: <>{select("code", t`What went wrong`, failCodes(), t`Choose a reason (optional)`)}
      <fieldset className="grid gap-2 sm:col-span-2"><legend className="eyebrow">{t`Whose fault`}</legend>
        {([["space", t`The space or machine`], ["member", t`The member or their file`]] as const).map(([value, label]) =>
          <label key={value} className="flex min-h-11 items-center gap-2 text-sm"><input type="radio" name={`${id}-fault`} value={value}
            checked={values.fault === value} onChange={() => set({ fault: value })} />{label}</label>)}
        <p className="text-sm text-muted">{t`A space fault puts the job back at the front of the queue for free. A member fault applies this type’s failure charge.`}</p>
      </fieldset>
      {text("percent_complete", t`Percent complete`, { numeric: true })}{text("actual_minutes", t`Minutes run`, { numeric: true })}
      {quantity(t`Material used`)}{text("reason", t`What happened`, { wide: true })}</>,
    collect: <>{text("pickup_code", t`Pickup code`, { autoFocus: true, hint: t`Type or scan the code the member shows. Leave blank when you hand it to the member in person.` })}
      {text("collector_name", t`Collected by (optional)`, { hint: t`Name of whoever picks it up for the member.` })}</>,
    urgent: <>{text("reason", t`Why it is urgent`, { wide: true, autoFocus: true, hint: t`Urgent jobs move ahead of the normal queue.` })}</>,
    assign: <>{select("machine_id", t`Machine`, machineChoices, t`Any machine (not assigned)`)}</>,
  };
  return <div className="grid gap-3 sm:grid-cols-2">{bodies[action]}</div>;
}
