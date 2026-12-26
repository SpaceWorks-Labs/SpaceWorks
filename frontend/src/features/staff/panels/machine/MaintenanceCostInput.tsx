import { t } from "@lingui/core/macro";
import { amountProblem } from "../../../../lib/decimalAmount";
import { boxText, readTypedAmount, shownBoxText } from "../../../../lib/typedNumber";
/** How a maintenance cost was paid: the finance ledger's own methods (#102: costs go to the ledger). */
export const COST_METHODS = [
    { value: "", get label() { return t`Not recorded`; } },
  { value: "cash", get label() { return t`Cash`; } },
  { value: "upi", get label() { return t`UPI`; } },
  { value: "bank_transfer", get label() { return t`Bank transfer`; } },
  { value: "card", get label() { return t`Card`; } },
  { value: "cheque", get label() { return t`Cheque`; } },
  { value: "online", get label() { return t`Online`; } },
  { value: "other", get label() { return t`Other`; } },
];

export type CostValue = { cost: string; method: string };
export const EMPTY_COST: CostValue = { cost: "", method: "" };

/** The request fields for a cost: the method only when one was chosen (the server records "other"). */
export function costBody({ cost, method }: CostValue, currency: string | undefined): { cost: string | null; cost_method?: string } {
  const amount = readTypedAmount(cost, currency, null, "en-US");
  return amount.state === "number" ? { cost: amount.exact, ...(method ? { cost_method: method } : {}) } : { cost: null };
}

/**
 * Cost plus "Paid by"; a cost above zero is recorded as maintenance spending in the finance ledger. "5.000" is refused
 * in a dollar space, never recorded as 5.00: the box itself keeps its form from being sent (line-web-04b r6 F2).
 */
export function MaintenanceCostInput({ currency, value, onChange }: { currency: string | undefined; value: CostValue; onChange: (value: CostValue) => void }) {
  const read = readTypedAmount(value.cost, currency, null, "en-US");
  const problem = read.state === "unreadable" || (read.state === "number" && read.value < 0) ? amountProblem(currency) : "";
  return <>
    <label className="eyebrow grid gap-1">
      {t`Cost (optional)`}<input className="desk-input" type="number" min="0" step="any" value={shownBoxText(value.cost)} aria-describedby="maintenance-cost-hint"
        ref={box => { box?.setCustomValidity(problem); }} aria-invalid={problem ? true : undefined}
        onChange={event => onChange({ ...value, cost: boxText(event.target) })} />
      {problem ? <span className="text-xs normal-case tracking-normal text-danger">{problem}</span> : null}
    </label>
    <label className="eyebrow grid gap-1">
      {t`Paid by`}<select className="desk-input" value={value.method} disabled={!value.cost.trim()}
        onChange={event => onChange({ ...value, method: event.target.value })}>
        {COST_METHODS.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}
      </select>
    </label>
    <p id="maintenance-cost-hint" className="text-sm text-muted sm:col-span-2">{t`A cost is recorded as maintenance spending in the finance ledger.`}</p>
  </>;
}
