import { t } from "@lingui/core/macro";
import { useState } from "react";
import { CommitNumberBox } from "../../components/ui/CommitNumber";

const units = () => [[1, t`seconds`], [60, t`minutes`], [3600, t`hours`], [86400, t`days`]] as const;
const largest = (seconds: number) => [86400, 3600, 60].find(size => seconds && seconds % size === 0) ?? (seconds ? 1 : 3600);

/** A length of time as a number and a unit. With `direction` it is before (negative) or after (positive) a moment. */
export function DurationInput({ label, seconds, onChange, direction = false, min = 0 }: { label: string; seconds: number | null;
  onChange: (seconds: number) => void; direction?: boolean; min?: number }) {
  const value = Number.isFinite(seconds) ? seconds ?? 0 : 0, length = Math.abs(value);
  const [unit, setUnit] = useState(() => largest(length));
  const [chosenAfter, setAfter] = useState(value > 0);
  const size = length % unit === 0 ? unit : largest(length);
  const after = !direction || (value ? value > 0 : chosenAfter);
  // Zero has no direction, so nothing is written as minus zero.
  const send = (count: number, nextSize: number, isAfter: boolean) => onChange(count ? count * nextSize * (isAfter ? 1 : -1) : 0);
  return <fieldset className="grid gap-1"><legend className="mb-1 text-sm font-semibold text-ink">{label}</legend>
    <div className="flex flex-wrap items-center gap-2">
      <CommitNumberBox live className="desk-input min-h-11 w-24 tabular-nums" aria-label={t`Number`} min={min} max={Math.floor(31536000 / size)} value={length / size} onCommit={count => send(count, size, after)} />
      <select className="desk-input min-h-11" aria-label={t`Unit`} value={size} onChange={event => { const next = Number(event.target.value); setUnit(next); send(length / size, next, after); }}>
        {units().filter(([option]) => option !== 1 || size === 1).map(([option, name]) => <option key={option} value={option}>{name}</option>)}</select>
      {direction ? <select className="desk-input min-h-11" aria-label={t`Before or after`} value={after ? "after" : "before"} onChange={event => { const isAfter = event.target.value === "after"; setAfter(isAfter); send(length / size, size, isAfter); }}>
        <option value="before">{t`before`}</option><option value="after">{t`after`}</option></select> : null}
    </div></fieldset>;
}
