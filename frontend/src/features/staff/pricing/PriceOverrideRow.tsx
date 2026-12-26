import { ph, t } from "@lingui/core/macro";
import { useId, useState } from "react";

import { SegmentedControl } from "../../../components/ui";
import type { PriceOverrideComponent, PriceOverrideWrite } from "./priceOverrideApi";
import { sourceWords, UNIT_WORDS } from "./priceOverrideApi";
import { BoxArt } from "../../../components/BoxSpinner";
import { currencyExponent, formatMoney } from "../../../lib/money";
import { amountProblem, typedAmount } from "../../../lib/decimalAmount";
import { useUnsavedWork } from "../../../lib/unsavedWork";
import { boxText, readTypedAmount } from "../../../lib/typedNumber";

type Mode = PriceOverrideComponent["mode"];

const MODES: { value: Mode; label: string }[] = [
  { value: "inherit", label: t`Inherit` }, { value: "free", label: t`Free` }, { value: "custom", label: t`Custom` },
];

// r4 F3 (decision 2326): read by the one reader; type="number" boxes give point-decimal text ("en-US"), and text the
// browser could not read is boxText's mark, so it is refused rather than read as an empty, uncapped box.
// r5 F2: in the currency's own decimals, so "1.000" is refused in a dollar space, never saved as 1.00.
const amountRead = (value: string, currency: string, stored: string | null) => readTypedAmount(value, currency, stored, "en-US");
const validAmount = (value: string, currency: string, stored: string | null) => { const read = amountRead(value, currency, stored); return read.state === "number" && read.value >= 0; };
const exactAmount = (value: string, currency: string, stored: string | null) => { const read = amountRead(value, currency, stored); return read.state === "number" ? read.exact : null; };
/** A stored amount as a number box shows it: the currency's own decimals, point as decimal sign. */
const boxAmount = (stored: string | null | undefined, currency: string) => stored == null ? "" : typedAmount(stored, currencyExponent(currency), "en-US");

export function effectiveText(row: PriceOverrideComponent, currency: string) {
  return t`Effective: ${ph({ effectiveAmount: formatMoney(row.effective_amount, currency) })} (${ph({ sourceWords: sourceWords(row.effective_source) })})`;
}

/** One price component of an item: Inherit / Free / Custom, with its effective price and source. */
export function PriceOverrideRow({ row, currency, editable, pending, onSave }: {
  row: PriceOverrideComponent; currency: string; editable: boolean; pending: boolean;
  onSave: (body: PriceOverrideWrite) => void;
}) {
  const id = useId();
  const [mode, setMode] = useState<Mode>(row.mode);
  const [amount, setAmount] = useState(boxAmount(row.amount, currency));
  const [cap, setCap] = useState(boxAmount(row.cap, currency));
  const code = currency.toUpperCase();
  const unit = UNIT_WORDS[row.unit];
  const dirty = mode !== row.mode || (mode === "custom" && (amount !== boxAmount(row.amount, currency) || cap !== boxAmount(row.cap, currency)));
  useUnsavedWork(dirty);
  const amountOk = mode !== "custom" || validAmount(amount, currency, row.amount);
  const capOk = mode !== "custom" || !row.has_cap || amountRead(cap, currency, row.cap).state === "empty" || validAmount(cap, currency, row.cap);
  const problem = (text: string, stored: string | null, otherwise: string) => amountRead(text, currency, stored).state === "unreadable" ? amountProblem(currency, "en-US") : otherwise;
  const save = () => onSave(mode === "custom"
    ? { component: row.component, mode, amount: exactAmount(amount, currency, row.amount) ?? "", ...(row.has_cap ? { cap: exactAmount(cap, currency, row.cap) } : {}) }
    : { component: row.component, mode });

  return <fieldset className="grid min-w-0 gap-3 py-4 first:pt-0 last:pb-0" aria-describedby={`${id}-effective`}>
    <legend className="float-left mb-1 w-full text-sm font-semibold text-ink">
      {row.label}{unit ? <span className="font-normal text-muted"> · {unit}</span> : null}
    </legend>
    {editable ? <SegmentedControl label={t`${ph({ label: row.label })} price`} value={mode} options={MODES} onChange={value => setMode(value as Mode)} />
      : <p className="text-sm text-ink">{mode === "custom" ? row.cap ? t`Custom: ${code} ${ph({ amount: row.amount ?? "0.00" })} (cap ${code} ${ph({ cap: row.cap })})` : t`Custom: ${code} ${ph({ amount: row.amount ?? "0.00" })}`
        : MODES.find(option => option.value === mode)?.label}</p>}
    {editable && mode === "custom" ? <div className="grid gap-3 sm:grid-cols-2">
      <div className="grid gap-1">
        <label className="grid gap-1 text-sm font-semibold text-ink">{t`Custom amount (${code})`}<input className="desk-input" type="number" inputMode="decimal" min="0" step="any" value={amount.replace("\u0000", "")} required
            aria-invalid={!amountOk} aria-describedby={amountOk ? undefined : `${id}-amount-error`} onChange={event => setAmount(boxText(event.target))} />
        </label>
        {amountOk ? null : <p id={`${id}-amount-error`} className="text-xs text-danger">{problem(amount, row.amount, t`Enter an amount of 0 or more.`)}</p>}
      </div>
      {row.has_cap ? <div className="grid gap-1">
        <label className="grid gap-1 text-sm font-semibold text-ink">{t`Cap (${code}, optional)`}<input className="desk-input" type="number" inputMode="decimal" min="0" step="any" value={cap.replace("\u0000", "")}
            aria-invalid={!capOk} aria-describedby={capOk ? undefined : `${id}-cap-error`} onChange={event => setCap(boxText(event.target))} />
        </label>
        {capOk ? null : <p id={`${id}-cap-error`} className="text-xs text-danger">{problem(cap, row.cap, t`Enter a cap of 0 or more, or leave it empty.`)}</p>}
      </div> : null}
    </div> : null}
    {editable && mode === "inherit" ? <p className="text-xs text-muted">{t`Follows the space default (${code} ${ph({ defaultAmount: row.default_amount })}).`}</p> : null}
    <p id={`${id}-effective`} className="text-sm tabular-nums text-muted">{effectiveText(row, currency)}</p>
    {editable && dirty ? <div className="flex flex-wrap gap-2">
      <button className="desk-button-primary" type="button" disabled={pending || !amountOk || !capOk} onClick={save}>
        {pending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Save ${ph({ label: row.label.toLowerCase() })}`}
      </button>
      <button className="desk-button-ghost" type="button" disabled={pending}
        onClick={() => { setMode(row.mode); setAmount(boxAmount(row.amount, currency)); setCap(boxAmount(row.cap, currency)); }}>{t`Discard`}</button>
    </div> : null}
  </fieldset>;
}
