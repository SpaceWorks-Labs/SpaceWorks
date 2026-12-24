import { ph, t } from "@lingui/core/macro";
import { useState } from "react";

import { Field } from "../../components/ui";
import { formatList } from "../../lib/format";
import { formatMoney, minorToDecimal } from "../../lib/money";
import { MinorAmountInput } from "./MinorAmountInput";
import type { Question } from "./types";

const MB = 1024 * 1024;
const MAX_MB = 10; // Mirrors backend forms_schema/file_values.py (10485760 bytes).
const asMegabytes = (bytes?: number) => bytes ? String(Math.round(bytes / MB * 100) / 100) : "";

/** The size limit of one file: people type megabytes, the form keeps bytes (screens-07 F20). */
export function MegabytesInput({ bytes, onChange }: { bytes?: number; onChange: (bytes: number) => void }) {
  const [text, setText] = useState(() => asMegabytes(bytes));
  const [seen, setSeen] = useState(bytes);
  if (seen !== bytes) {
    setSeen(bytes);
    if (Math.round(Number(text) * MB) !== bytes) setText(asMegabytes(bytes));
  }
  return <Field label={t`Maximum size per file (MB)`} hint={t`Up to ${ph({ maximum: MAX_MB })} MB.`}><input className="desk-input" type="number" required min={0.01} max={MAX_MB} step={0.01}
    value={text} onChange={event => { setText(event.target.value); if (event.target.value.trim()) onChange(Math.round(Number(event.target.value) * MB)); }} /></Field>;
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
