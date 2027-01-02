import { useEffect, useState, type InputHTMLAttributes } from "react";
import { boxText } from "../../lib/typedNumber";
import { numberFromInput } from "./NumberInput";

type BoxProps = Omit<InputHTMLAttributes<HTMLInputElement>, "value" | "onChange" | "type" | "min" | "max"> & {
  value: number; min: number; max?: number; onCommit: (value: number) => void;
  /** Applies each valid number while typing; an out-of-range one still waits until the box is left. */
  live?: boolean;
};

/** A number typed freely: it is only forced into its limits on blur or Enter, so typing "1" on the way to "120" never clamps. */
export function CommitNumberBox({ value, min, max = Number.MAX_SAFE_INTEGER, step = 1, onCommit, live = false, className = "desk-input min-h-11 tabular-nums", ...rest }: BoxProps) {
  const [draft, setDraft] = useState(String(value));
  useEffect(() => setDraft(current => numberFromInput(current) === value ? current : String(value)), [value]);
  const fit = (number: number) => Math.min(max, Math.max(min, step === 1 ? Math.trunc(number) : number));
  const commit = () => {
    // Empty or unreadable text goes back to the saved value; it is never committed as 0 (decision 2326).
    const number = numberFromInput(draft);
    if (!Number.isFinite(number)) { setDraft(String(value)); return; }
    const next = fit(number);
    setDraft(String(next));
    if (next !== value) onCommit(next);
  };
  return <input {...rest} className={className} type="number" inputMode="decimal" min={min} max={max === Number.MAX_SAFE_INTEGER ? undefined : max} step={step} value={draft}
    onChange={event => {
      setDraft(event.target.value);
      const number = numberFromInput(boxText(event.target));
      if (live && Number.isFinite(number) && fit(number) === number && number !== value) onCommit(number);
    }} onBlur={commit}
    onKeyDown={event => { if (event.key === "Enter") { event.preventDefault(); commit(); } }} />;
}

/** The same box with its label. */
export function CommitNumber({ label, ...box }: BoxProps & { label: string }) {
  return <label className="grid gap-1 text-xs font-semibold text-muted"><span>{label}</span><CommitNumberBox {...box} /></label>;
}
