import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { SearchField } from "../../../components/ui/SearchField";

/** One judge of the event, as the rounds list names them (`judges`). */
export type JudgeRow = { judge_role_assignment_id: number; name: string; active: boolean; track_ids: number[];
  /** False: outside the unit of a limited viewer, whose save is refused except in the rounds that already seat them. */
  selectable?: boolean; seated_round_ids?: number[] };
export type JudgeNames = ReadonlyMap<number, string>;

export const judgeNames = (judges: readonly JudgeRow[] = []): JudgeNames =>
  new Map(judges.flatMap(row => row.name ? [[row.judge_role_assignment_id, row.name] as const] : []));

/** The number stays only as a fallback, for a judge this viewer may not be shown by name. */
export const judgeName = (names: JudgeNames, id: number) => names.get(id) || t`Judge ${id}`;

/** Ticking judges by name; the form sends the role assignment each name stands for. */
export function JudgePicker({ legend, hint, judges, value, onChange, roundId }: {
  legend: string; hint?: string; judges: readonly JudgeRow[]; value: number[]; onChange: (next: number[]) => void;
  /** The round being edited (0 for a new one). Without it the choice serves every round of the event. */
  roundId?: number }) {
  const [term, setTerm] = useState("");
  const names = judgeNames(judges);
  // A judge who stepped down but is still in the saved choice stays listed, so they can be taken out.
  const rows = judges.filter(row => row.active || value.includes(row.judge_role_assignment_id));
  const unlisted = value.filter(id => !judges.some(row => row.judge_role_assignment_id === id));
  const barred = (row: JudgeRow) => row.selectable === false
    && !(roundId === undefined ? row.seated_round_ids?.length : row.seated_round_ids?.includes(roundId));
  const listed = [...rows.map(row => ({ id: row.judge_role_assignment_id, active: row.active, barred: barred(row) })), ...unlisted.map(id => ({ id, active: false, barred: false }))];
  const wanted = term.trim().toLowerCase();
  const shown = listed.filter(row => !wanted || judgeName(names, row.id).toLowerCase().includes(wanted));
  const active = rows.filter(row => row.active && row.selectable !== false).map(row => row.judge_role_assignment_id);
  const toggle = (id: number, on: boolean) => onChange(on ? [...value, id] : value.filter(row => row !== id));
  return <fieldset className="grid gap-2"><legend className="mb-1 text-sm font-semibold text-ink">{legend}</legend>
    {hint ? <p className="text-xs text-muted">{hint}</p> : null}
    {!listed.length ? <p className="text-sm text-muted">{t`No approved judges yet. Approve judges in the event's Team tab first.`}</p> : null}
    {listed.length > 12 ? <SearchField className="desk-input min-h-11" aria-label={t`Find a judge`} placeholder={t`Find a judge`} value={term} onChange={event => setTerm(event.target.value)} /> : null}
    <div className="grid gap-x-4 sm:grid-cols-2">{shown.map(row => <label key={row.id} className="flex min-h-11 items-center gap-3 text-sm">
      <input type="checkbox" checked={value.includes(row.id)} disabled={row.barred && !value.includes(row.id)} onChange={event => toggle(row.id, event.target.checked)} />
      <span className="break-words">{row.active ? judgeName(names, row.id) : t`${ph({ judge: judgeName(names, row.id) })} (no longer judging)`}
        {row.barred ? <span className="block text-xs text-muted">{t({ id: "events.judges.outsideUnit", message: "Not in your unit. Ask staff of the whole space to choose this judge." })}</span> : null}</span></label>)}</div>
    {active.length > 1 ? <button type="button" className="desk-button min-h-11 justify-self-start" disabled={active.every(id => value.includes(id))}
      onClick={() => onChange([...new Set([...value, ...active])])}>{t`Choose every judge`}</button> : null}
  </fieldset>;
}
