import { ph, t } from "@lingui/core/macro";
import { useId, useState } from "react";

import { Field } from "../../components/ui";
import { OptionalNumberInput } from "../../components/ui/NumberInput";
import { boxText, readTypedNumber } from "../../lib/typedNumber";
import { formatList } from "../../lib/format";
import { formatMoney, minorToDecimal } from "../../lib/money";
import { MinorAmountInput } from "./MinorAmountInput";
import type { Question } from "./types";

const MB = 1024 * 1024;
const MAX_MB = 10; // Mirrors backend forms_schema/file_values.py (10485760 bytes).
const asMegabytes = (bytes?: number) => bytes ? String(Math.round(bytes / MB * 100) / 100) : "";
/** The bytes a box's text means, or NaN while it is empty or unreadable (line-web-04b-r5): never the old size kept silently. */
const bytesOf = (text: string) => {
  const read = readTypedNumber(text, 2, "en-US");
  return read.state === "number" ? Math.round(read.value * MB) : Number.NaN;
};

/** The size limit of one file: people type megabytes, the form keeps bytes (screens-07 F20). */
export function MegabytesInput({ bytes, onChange }: { bytes?: number; onChange: (bytes: number) => void }) {
  const [text, setText] = useState(() => asMegabytes(bytes));
  const [seen, setSeen] = useState(bytes);
  if (!Object.is(seen, bytes)) {
    setSeen(bytes);
    if (!Object.is(bytesOf(text), bytes)) setText(asMegabytes(bytes));
  }
  const read = readTypedNumber(text, 2, "en-US");
  const problem = read.state === "empty" ? t`Enter a number.` : read.state === "unreadable" ? t`Enter a valid number.` : undefined;
  return <Field label={t`Maximum size per file (MB)`} hint={t`Up to ${ph({ maximum: MAX_MB })} MB.`} error={problem}><input className="desk-input" type="number" required min={0.01} max={MAX_MB} step={0.01}
    value={text.replace("\u0000", "")} onChange={event => { const next = boxText(event.target); setText(next); onChange(bytesOf(next)); }} /></Field>;
}

/** One optional limit of a question (line-web-04b-r5): empty is no limit; unreadable text, or a part number where a whole one
 *  is needed, is NaN, named here, and refused on save, never read as no limit. */
export function BoundInput({ label, value, whole, onChange }: { label: string; value?: number; whole: boolean; onChange: (value?: number) => void }) {
  const id = useId();
  // A part number stays in the box as typed (so the person sees it), is named here and is refused by the server's check.
  const bad = typeof value === "number" && (Number.isNaN(value) || (whole && !Number.isInteger(value)));
  return <label className="grid gap-1 text-sm"><span id={`${id}-label`}>{label}</span><OptionalNumberInput className="desk-input" step={whole ? 1 : "any"} value={value ?? null}
    aria-labelledby={`${id}-label`} aria-invalid={bad || undefined} aria-describedby={bad ? id : undefined} onChange={next => onChange(next ?? undefined)} />
    {bad ? <span id={id} className="text-xs text-danger">{whole ? t`Enter a whole number.` : t`Enter a valid number.`}</span> : null}</label>;
}

/** The smallest and largest amount, typed as money. One stored limit applies to every listed currency, so each is shown. */
export function MoneyLimits({ value, onChange }: { value: Question["money"]; onChange: (money: NonNullable<Question["money"]>) => void }) {
  const currencies = value?.currencies ?? [];
  const currency = currencies[0] ?? "USD";
  const hint = (minor?: number) => currencies.length > 1 && minor !== undefined
    ? t`For each currency: ${ph({ amounts: formatList(currencies.map(code => formatMoney(minorToDecimal(minor, code), code)), "unit") })}` : t`In ${currency}`;
  const limit = (key: "min_minor" | "max_minor", label: string) => <Field label={label} optional hint={hint(value?.[key])}>
    <MinorAmountInput value={value?.[key]} currency={currency} onChange={minor => onChange({ ...value, currencies, [key]: minor ?? undefined })} /></Field>;
  return <>{limit("min_minor", t`Smallest amount`)}{limit("max_minor", t`Largest amount`)}</>;
}
