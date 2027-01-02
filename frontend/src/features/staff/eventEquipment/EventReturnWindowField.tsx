import { t } from "@lingui/core/macro";
import { useState } from "react";

import { Field } from "../../../components/ui";
import { eventErrorText } from "../eventUi";
import { useReturnWindow } from "./eventEquipmentApi";
import { BoxArt } from "../../../components/BoxSpinner";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { useUnsavedWork } from "../../../lib/unsavedWork";
import { parseIntegerDraft } from "../../../lib/integerDraft";
import { boxText, shownBoxText } from "../../../lib/typedNumber";

const text = (hours: number | null) => (hours ? String(hours) : "");

/**
 * Decision 221b: event loans fall due N hours after the event ends (blank = at the end).
 * Applies to loans issued after the change; the server needs event edit_details.
 */
export function EventReturnWindowField({ makerspaceId, eventId, hours }: { makerspaceId: number; eventId: number; hours: number | null }) {
  const save = useReturnWindow(makerspaceId, eventId);
  const [draft, setDraft] = useState<string | null>(null);
  const value = draft ?? text(hours);
  const hoursRead = parseIntegerDraft(value, 0, 720);
  const valid = value.trim() === "" || hoursRead.error === null;
  const dirty = value.trim() !== text(hours);
  useUnsavedWork(dirty);
  return <form className="grid gap-2" aria-label={t`Equipment return window`} onSubmit={(event) => {
    event.preventDefault();
    if (!valid || !dirty) return;
    save.mutate(hoursRead.value, { onSuccess: () => setDraft(null) });
  }}>
    <Field label={t`Items due N hours after the event ends (blank = at event end)`}
      hint={t`Between 0 and 720 hours. Loans already handed out keep their due time.`}>
      <input className="desk-input w-full sm:max-w-40" type="number" inputMode="numeric" min={0} max={720} step={1}
        value={shownBoxText(value)} disabled={save.isPending} onChange={(event) => { setDraft(boxText(event.target)); save.reset(); }} />
    </Field>
    <div className="flex flex-wrap items-center gap-2">
      <button className="desk-button" type="submit" disabled={!valid || !dirty || save.isPending}>
        {save.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Save return window`}</button>
      {dirty ? <button className="desk-button-ghost" type="button" disabled={save.isPending} onClick={() => setDraft(null)}>{t`Discard`}</button> : null}
    </div>
    {!valid ? <p className="text-sm text-danger" role="alert">{t`Enter a whole number of hours from 0 to 720, or leave it blank.`}</p> : null}
    {save.error ? <p className="text-sm text-danger" role="alert">{eventErrorText(save.error)}</p> : null}
    {save.isSuccess && !dirty ? <LiveStatus className="text-sm text-muted">{t`Return window saved.`}</LiveStatus> : null}
  </form>;
}
