import { ph, t } from "@lingui/core/macro";
import { useId } from "react";

import { amountProblem } from "../../../lib/decimalAmount";
import { readTypedAmount } from "../../../lib/typedNumber";

const MAX_AMOUNTS = 8;

/**
 * An amount typed in the space's `currency` (line-web-04b r5 F2): "10,50" is 10.50, and "1.000" is refused in a
 * dollar space rather than read as 1. Text left as a `stored` amount was shown is that stored amount (r5 F3). While
 * the currency is not known yet only such untouched text is read; nothing is read in a guessed currency.
 */
export function typedAmountOrNull(text: string, currency: string | undefined, stored: readonly string[] = []): string | null {
  if (!currency) return stored.includes(text.trim()) ? text.trim() : null;
  const plain = readTypedAmount(text, currency);
  const read = plain.state === "number" ? plain
    : stored.map(amount => readTypedAmount(text, currency, amount)).find(each => each.state === "number") ?? plain;
  return read.state === "number" && read.value >= 0 ? read.exact : null;
}

/** The amounts to send: empty boxes are left out, never sent as 0; null while any box holds an unclear amount. */
export function amountList(boxes: string[], currency: string | undefined, stored: readonly string[] = []): string[] | null {
  const read = boxes.filter(text => text.trim()).map(text => typedAmountOrNull(text, currency, stored));
  return read.every((amount): amount is string => amount !== null) ? read : null;
}

/** What to say under a box whose amount cannot be read. */
export const amountListProblem = (currency: string | undefined) => currency ? amountProblem(currency) : t`Enter an amount like 12.50.`;

/**
 * One box per suggested amount (line-web-04b lead from screens-01b): a decimal comma in one box ("10,50") can never be
 * read as two amounts, as it was when every amount shared one box split at the commas.
 */
export function AmountListField({ label, hint, boxes, currency, stored, onChange }: {
  label: string; hint: string; boxes: string[]; currency: string | undefined; stored: readonly string[]; onChange: (boxes: string[]) => void;
}) {
  const base = useId();
  const shown = boxes.length ? boxes : [""];
  const change = (index: number, text: string) => onChange(shown.map((box, at) => at === index ? text : box));
  return <fieldset className="grid min-w-0 gap-2">
    <legend className="text-sm font-semibold text-ink">{label}</legend>
    <p className="text-xs text-muted">{hint}</p>
    {shown.map((box, index) => {
      const problem = box.trim() && typedAmountOrNull(box, currency, stored) === null ? amountListProblem(currency) : undefined;
      const id = `${base}-${index}`;
      return <div key={index} className="grid gap-1">
        <div className="flex min-w-0 items-center gap-2">
          <input className="desk-input min-w-0 flex-1 tabular-nums" inputMode="decimal" value={box} aria-invalid={problem ? true : undefined}
            aria-label={t`Suggested amount ${ph({ number: index + 1 })}`} aria-describedby={problem ? `${id}-error` : undefined}
            onChange={event => change(index, event.target.value)} />
          <button type="button" className="desk-button-ghost" onClick={() => onChange(shown.filter((_, at) => at !== index))}
            aria-label={t`Remove suggested amount ${ph({ number: index + 1 })}`}>{t`Remove`}</button>
        </div>
        {problem ? <span id={`${id}-error`} className="text-xs text-danger">{problem}</span> : null}
      </div>;
    })}
    <button type="button" className="desk-button justify-self-start" disabled={shown.length >= MAX_AMOUNTS}
      onClick={() => onChange([...shown, ""])}>{t`Add an amount`}</button>
  </fieldset>;
}
