import { ph, t } from "@lingui/core/macro";
import { useId } from "react";

import { readTypedNumber } from "../../../lib/typedNumber";

const MAX_AMOUNTS = 8;

/** An amount as typed in this language ("10,50" is 10.50), or null when it is not one clear number of 0 or more. */
export function typedAmountOrNull(text: string): string | null {
  const read = readTypedNumber(text, 3);
  return read.state === "number" && read.value >= 0 ? read.exact : null;
}

/** The amounts to send: empty boxes are left out, never sent as 0; null while any box holds an unclear amount. */
export function amountList(boxes: string[]): string[] | null {
  const typed = boxes.filter(text => text.trim());
  const read = typed.map(typedAmountOrNull);
  return read.every((amount): amount is string => amount !== null) ? read : null;
}

/**
 * One box per suggested amount (line-web-04b lead from screens-01b): a decimal comma in one box ("10,50") can never be
 * read as two amounts, as it was when every amount shared one box split at the commas.
 */
export function AmountListField({ label, hint, boxes, onChange }: {
  label: string; hint: string; boxes: string[]; onChange: (boxes: string[]) => void;
}) {
  const base = useId();
  const shown = boxes.length ? boxes : [""];
  const change = (index: number, text: string) => onChange(shown.map((box, at) => at === index ? text : box));
  return <fieldset className="grid min-w-0 gap-2">
    <legend className="text-sm font-semibold text-ink">{label}</legend>
    <p className="text-xs text-muted">{hint}</p>
    {shown.map((box, index) => {
      const problem = box.trim() && typedAmountOrNull(box) === null ? t`Enter an amount like 12.50.` : undefined;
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
