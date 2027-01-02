import { ph, t } from "@lingui/core/macro";
import { useState } from "react";

import { Modal } from "../../components/ui";
import { formInstant, formTime, formWall } from "../events/clockChange";
import { formatEventDateTime } from "../events/formatEventDateTime";
import { EventField } from "./EventField";
import type { EventFormValues } from "./EventFormFields";
import { timeZoneChoices } from "./eventSeriesRecurrence";

const TIMES = ["starts_at", "ends_at", "registration_cutoff_at"] as const;
type Times = Pick<EventFormValues, (typeof TIMES)[number]>;

/** The same moments, written on the clock of `to`. */
export function sameMoment(values: Times, from: string, to: string): Times {
  return moved(values, text => formTime(formInstant(text, from), to) || text);
}

/** The same hours on the clock of `to`: other moments. */
const sameHours = (values: Times, from: string): Times => moved(values, text => formWall(text, from));

function moved(values: Times, move: (text: string) => string): Times {
  return { starts_at: move(values.starts_at), ends_at: move(values.ends_at),
    registration_cutoff_at: values.registration_cutoff_at ? move(values.registration_cutoff_at) : values.registration_cutoff_at };
}

/**
 * The event's zone, next to its times. Once a time is typed, another zone means either other hours or another
 * moment, so staff choose; nothing moves by itself (screens-01a-r2 F1).
 */
export function EventZoneField({ values, setValues, settings, disabled, canMoveTimes }: {
  values: EventFormValues; setValues: (values: EventFormValues) => void; settings: boolean; disabled: boolean;
  /** False for staff who may edit details but not the schedule: they can only rename the clock. */
  canMoveTimes: boolean;
}) {
  const [asked, setAsked] = useState<string | null>(null);
  const zone = values.timezone_name;
  const apply = (next: string, times?: Times) => { setValues({ ...values, ...times, timezone_name: next }); setAsked(null); };
  const pick = (next: string) => {
    const moves = TIMES.some(key => { const text = values[key]; return text && formInstant(text, zone) !== formInstant(formWall(text, zone), next); });
    if (moves) setAsked(next); else apply(next);
  };
  const first = values.starts_at || values.ends_at || values.registration_cutoff_at || "";
  const moment = formInstant(first, zone);
  const hours = asked ? formInstant(formWall(first, zone), asked) : undefined;
  return <>
    <EventField label={t`Event time zone`} settings={settings} wide helper={t`The event's times are typed and shown on this clock, for you and for guests.`}>
      <select className="desk-input w-full min-w-0" value={zone} required disabled={disabled} onChange={event => pick(event.target.value)}>
        {timeZoneChoices(zone).map(name => <option key={name} value={name}>{name}</option>)}
      </select>
    </EventField>
    <Modal open={asked !== null} title={t`Change the event's time zone?`} onClose={() => setAsked(null)}
      footer={<div className="desk-actions flex flex-col-reverse gap-2 sm:flex-row sm:flex-wrap sm:justify-end">
        <button className="desk-button" type="button" onClick={() => setAsked(null)}>{t`Keep ${ph({ zone })}`}</button>
        <button className="desk-button" type="button" onClick={() => { if (asked) apply(asked, sameMoment(values, zone, asked)); }}>{t`Keep the moment`}</button>
        {canMoveTimes ? <button className="desk-button-primary" type="button" onClick={() => { if (asked) apply(asked, sameHours(values, zone)); }}>{t`Keep the hours`}</button> : null}
      </div>}>
      {asked && moment && hours ? <div className="grid gap-3 text-sm">
        <p>{t`The first time in this form is now ${ph({ time: formatEventDateTime(moment, zone) })}. Choose what stays the same.`}</p>
        <ul className="grid list-disc gap-2 pl-5">
          {canMoveTimes ? <li>{t`Keep the hours: it becomes ${ph({ time: formatEventDateTime(hours, asked) })}, another moment.`}</li> : null}
          <li>{t`Keep the moment: it is shown as ${ph({ time: formatEventDateTime(moment, asked) })}.`}</li>
        </ul>
        {canMoveTimes ? null : <p className="text-muted">{t`You may not move this event's times, so only the clock can change.`}</p>}
        {settings ? <p className="text-muted">{t`Ticket sales, sessions and other saved times keep their moment either way.`}</p> : null}
      </div> : null}
    </Modal>
  </>;
}
