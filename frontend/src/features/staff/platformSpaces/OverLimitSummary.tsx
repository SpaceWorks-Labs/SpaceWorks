import { plural, t } from "@lingui/core/macro";
import { moduleLabel } from "../../../lib/moduleLabels";
import { limitLabel } from "./limitCopy";
import type { OverLimitSpace } from "./plansApi";

function stillUsing(keys: string[]) {
  const names = keys.map(moduleLabel).join(", ");
  return t`Still using, no longer included: ${names}`;
}

/**
 * Decision 1132(c): lowering a plan's limits or removing a feature never fails and never deletes anything. The save
 * answers with the spaces already above the new numbers, and this says so in plain words next to what still works.
 * The server lists at most 50 spaces and counts all of them (`over_limit_total`).
 */
export function OverLimitSummary({ spaces, total, onDone, confirm }: { spaces: OverLimitSpace[]; onDone: () => void;
  /** `over_limit_total`: every affected space, while `spaces` holds at most the first 50. */
  total?: number;
  /** Dry-run mode: nothing is saved yet; the operator confirms or goes back. */
  confirm?: { onConfirm: () => void; pending: boolean } }) {
  const count = total ?? spaces.length;
  const shown = spaces.length;
  return <section aria-label={t`Spaces over the new plan`} className="grid gap-3 rounded-2xl border border-warn/40 bg-warn/10 p-4">
    <h3 className="title-section">{confirm ? t`Some spaces would be over this plan.` : t`Plan saved. Some spaces are now over it.`}</h3>
    {confirm ? <p className="text-sm text-ink">{t`Nothing is saved yet. Saving deletes nothing: these spaces keep what they have but cannot add more past a limit.`}</p> : null}
    <p className="text-sm text-ink">{plural(count, {
      one: "# space on this plan is above the new limits or uses a feature the plan no longer includes. Nothing was deleted and everything they already have keeps working. They can't add more past a limit, or switch a removed feature on again, until they are back under it or you raise the plan.",
      other: "# spaces on this plan are above the new limits or use a feature the plan no longer includes. Nothing was deleted and everything they already have keeps working. They can't add more past a limit, or switch a removed feature on again, until they are back under it or you raise the plan." })}</p>
    {count > shown ? <p className="text-sm text-muted">{t({ id: "platform.plans.overLimitShowing",
      message: `Showing the first ${shown} of ${count} spaces, by space number.` })}</p> : null}
    <ul className="grid gap-2 text-sm">{spaces.map(space => <li key={space.makerspace_id} className="rounded-lg border border-line bg-panel p-3">
      <p className="font-semibold text-ink">{space.name}</p>
      {space.resources.map(row => { const label = limitLabel(row.key); const { used, limit } = row;
        return <p key={row.key} className="text-muted">{t`${label}: using ${used}, limit ${limit}`}</p>; })}
      {space.disallowed_modules.length ? <p className="text-muted">{stillUsing(space.disallowed_modules)}</p> : null}
    </li>)}</ul>
    {confirm ? <div className="flex flex-wrap gap-2">
      <button type="button" className="desk-button-primary" disabled={confirm.pending} onClick={confirm.onConfirm}>{t`Save the plan anyway`}</button>
      <button type="button" className="desk-button" disabled={confirm.pending} onClick={onDone}>{t`Back to editing`}</button>
    </div> : <button type="button" className="desk-button w-full sm:w-fit" onClick={onDone}>{t`Done`}</button>}
  </section>;
}
