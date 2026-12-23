import { ph, t } from "@lingui/core/macro";
import { createContext, useContext, useState } from "react";
import { Field } from "../../components/ui/Field";
import { isoToWallTime, wallTimeToIso } from "../../lib/format";

/** The time zone of the event whose screens are inside; every time input below reads it. */
export const EventTimeZone = createContext<string | undefined>(undefined);

/**
 * A date and time typed on the EVENT's clock, whatever zone the organiser's browser is in, so every form of one
 * event means the same moment by 18:00. The value going in and out is the UTC instant.
 */
export function EventTimeInput({ label, value, timeZone: given, onChange, hint, error, required = false, disabled = false }: { label: string; value: string | null | undefined;
  timeZone?: string; onChange: (iso: string | null) => void; hint?: string; error?: string; required?: boolean; disabled?: boolean }) {
  const inherited = useContext(EventTimeZone);
  const timeZone = given ?? inherited;
  // The typed text is kept while it still stands for the value: a year typed digit by digit is not rewritten.
  const [raw, setRaw] = useState("");
  const current = value ?? null;
  const shown = raw && (wallTimeToIso(raw, timeZone) ?? null) === (current && new Date(current).toISOString()) ? raw : isoToWallTime(current, timeZone);
  const zone = timeZone ? t`Event time (${ph({ timeZone })}).` : t`Your local time.`;
  return <Field label={label} error={error} hint={hint ? `${zone} ${hint}` : zone}>
    <input className="desk-input min-h-11" type="datetime-local" required={required} disabled={disabled} value={shown}
      onChange={event => { setRaw(event.target.value); onChange(wallTimeToIso(event.target.value, timeZone) ?? null); }} /></Field>;
}
