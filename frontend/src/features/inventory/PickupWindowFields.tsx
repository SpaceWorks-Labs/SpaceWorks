import { t } from "@lingui/core/macro";
import { dateProblem } from "../../lib/dateProblem";
import { knownZone, unreadableDate, wallTimeToIso } from "../../lib/format";
/** The optional "When will you collect?" window (`loans.reservations`). Values are datetime-local strings on the
 *  space's clock (decision 2306); without a known zone, the browser's. */
export type PickupWindow = { from: string; until: string };

const instant = (value: string, timeZone?: string) => value ? wallTimeToIso(value, knownZone(timeZone)) : undefined;

export function pickupWindowProblem(window: PickupWindow, now = Date.now(), timeZone?: string) {
  // Left out, an unreadable time would become the server's own default (space-clock-r6 F1).
  const unreadable = [window.from, window.until].find(unreadableDate);
  if (unreadable) return dateProblem(unreadable);
  const fromIso = instant(window.from, timeZone);
  const untilIso = instant(window.until, timeZone);
  const from = fromIso ? new Date(fromIso).getTime() : null;
  const until = untilIso ? new Date(untilIso).getTime() : null;
  if (from !== null && from < now - 5 * 60_000) return t`Pick a collection time that hasn't passed.`;
  if (until !== null && until <= (from ?? now)) return t`The window must end after it starts.`;
  return "";
}

/** ISO datetimes for the request body; empty fields are left out so the server applies its own default. */
export function pickupWindowPayload(window: PickupWindow, timeZone?: string) {
  const from = instant(window.from, timeZone);
  const until = instant(window.until, timeZone);
  return { ...(from ? { pickup_from: from } : {}), ...(until ? { pickup_until: until } : {}) };
}

export function PickupWindowFields({ value, onChange, timeZone }: { value: PickupWindow; onChange: (next: PickupWindow) => void; timeZone?: string }) {
  const problem = pickupWindowProblem(value, Date.now(), timeZone);
  const zone = knownZone(timeZone);
  return <fieldset className="grid gap-2">
    <legend className="mb-1 text-sm font-semibold text-ink">{t`When will you collect? (optional)`}</legend>
    {zone ? <p className="text-sm text-muted">{t`Times are in the space's time zone (${zone}).`}</p> : null}
    <div className="grid gap-2 sm:grid-cols-2">
      <label className="block text-sm text-muted">{t`From`}<input className="desk-input mt-1 w-full" type="datetime-local" value={value.from} onChange={event => onChange({ ...value, from: event.target.value })} />
      </label>
      <label className="block text-sm text-muted">{t`Until`}<input className="desk-input mt-1 w-full" type="datetime-local" value={value.until} onChange={event => onChange({ ...value, until: event.target.value })} />
      </label>
    </div>
    {problem ? <p role="alert" className="text-sm text-danger">{problem}</p>
      : <p className="text-sm text-muted">{t`Staff hold the items for you from when they accept. An uncollected request may expire.`}</p>}
  </fieldset>;
}
