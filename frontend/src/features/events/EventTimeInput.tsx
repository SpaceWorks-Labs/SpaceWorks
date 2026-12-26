import { ph, t } from "@lingui/core/macro";
import { createContext, useContext, useEffect, useRef, useState, type ChangeEvent } from "react";
import { Field } from "../../components/ui/Field";
import { isoToWallTime, knownZone, typedInstant, unreadableDate, wallTimeToIso } from "../../lib/format";
import { dateProblem } from "../../lib/dateProblem";
import { twiceThatNight } from "./clockChange";
import { formatEventDateTime } from "./formatEventDateTime";

/** The time zone of the event whose screens are inside; every time input below reads it. */
export const EventTimeZone = createContext<string | undefined>(undefined);

/** One instant on the event's own clock, with its zone named, for every list and sentence on an event's screens. */
export function useEventDateTime() {
  const timeZone = useContext(EventTimeZone);
  return (value: string) => formatEventDateTime(value, timeZone);
}

/** "20 Nov 2026, 10:00 GMT+5:30 – …" on the event's own clock, for a booking or room window shown on an event's screens. */
export function useEventWindow() {
  const timeZone = useContext(EventTimeZone);
  return (window: { starts_at: string; ends_at: string }) =>
    `${formatEventDateTime(window.starts_at, timeZone)} – ${formatEventDateTime(window.ends_at, timeZone)}`;
}

/**
 * The state behind every event time box: the text on the EVENT's clock, and the sentence that names that clock.
 * The value going in and out is the UTC instant. Forms with their own label layout spread `inputProps` on an input.
 */
export function useEventTime(value: string | null | undefined, onChange: (iso: string | null) => void, given?: string) {
  const inherited = useContext(EventTimeZone);
  const timeZone = knownZone(given ?? inherited);
  // The typed text is kept while it still stands for the value: a year typed digit by digit is not rewritten.
  const [raw, setRaw] = useState("");
  const parsed = value ? new Date(value) : null;
  const current = parsed && !Number.isNaN(parsed.getTime()) ? parsed.toISOString() : null;
  // Text that is no date (the year 20266) is handed on as typed, never as null: null is "no end" to every form here.
  const typed = Boolean(raw) && (unreadableDate(raw) ? raw === value : (wallTimeToIso(raw, timeZone) ?? null) === current);
  const problem = typed ? dateProblem(raw) : "";
  const box = useRef<HTMLInputElement>(null);
  useEffect(() => { box.current?.setCustomValidity(problem); }, [problem]);
  const meant = isoToWallTime(current, timeZone);
  const zone = timeZone ? t`Event time (${ph({ timeZone })}).` : t`Your local time.`;
  // The hour the clocks skip in spring: say which time is really stored instead of moving it in silence.
  const skipped = typed && !problem && raw >= "1970" && raw.slice(0, 16) !== meant;
  // The hour that comes twice in autumn: typed text means the first one (decision 2339), and staff are told which.
  const twice = skipped ? null : twiceThatNight(current, timeZone);
  return {
    problem,
    hint: skipped ? `${zone} ${t`The clocks change that day, so this time does not exist. It is saved as ${ph({ time: meant.slice(11) })}.`}`
      : twice === "first" ? `${zone} ${t`This time comes twice that night; the first one is saved.`}`
      : twice === "second" ? `${zone} ${t`This time comes twice that night; the second one is saved.`}` : zone,
    inputProps: { ref: box, type: "datetime-local" as const, value: typed ? raw : meant,
      onChange: (event: ChangeEvent<HTMLInputElement>) => { setRaw(event.target.value); onChange(typedInstant(event.target.value, timeZone)); } },
  };
}

/**
 * A date and time typed on the EVENT's clock, whatever zone the organiser's browser is in, so every form of one
 * event means the same moment by 18:00.
 */
export function EventTimeInput({ label, value, timeZone, onChange, hint, error, required = false, disabled = false }: { label: string; value: string | null | undefined;
  timeZone?: string; onChange: (iso: string | null) => void; hint?: string; error?: string; required?: boolean; disabled?: boolean }) {
  const time = useEventTime(value, onChange, timeZone);
  return <Field label={label} error={time.problem || error} hint={hint ? `${time.hint} ${hint}` : time.hint}>
    <input className="desk-input min-h-11 w-full min-w-0" required={required} disabled={disabled} {...time.inputProps} /></Field>;
}
