import { t } from "@lingui/core/macro";
import { useId } from "react";

import { amountProblem } from "../../../../lib/decimalAmount";
import { parseIntegerDraft } from "../../../../lib/integerDraft";
import { boxText, readTypedAmount, readTypedNumber, shownBoxText } from "../../../../lib/typedNumber";
import type { ServiceDraft } from "./serviceDrafts";

type Manual = ServiceDraft["manual"];

/**
 * The numbers of one usage entry, read once for the boxes and for the request (line-web-04b r6 F3): an unreadable price
 * or amount of material is a problem at its box, never left out of the entry. `material` is off when nothing is metered.
 */
export function manualUsageNumbers(manual: Manual, currency: string | undefined, material = true) {
  const minutes = parseIntegerDraft(manual.duration_minutes, 0);
  const percent = manual.outcome === "failed" ? parseIntegerDraft(manual.percent_complete, 0, 100) : { value: 100, error: null };
  const used = readTypedNumber(material ? manual.quantity : "", 3, "en-US");
  const price = readTypedAmount(manual.price ?? "", currency, null, "en-US");
  const quantityProblem = used.state === "unreadable" || (used.state === "number" && used.value < 0) ? t`Enter an amount of 0 or more, with up to 3 decimals.` : null;
  const priceProblem = price.state === "unreadable" || (price.state === "number" && price.value < 0) ? amountProblem(currency) : null;
  return {
    minutes: minutes.value, percent: percent.value,
    quantity: used.state === "number" ? used.exact : undefined, price: price.state === "number" ? price.exact : undefined,
    // Minutes are empty when the form opens: the button stays off, with no message before anything was typed.
    problems: { minutes: manual.duration_minutes ? minutes.error : null, percent: percent.error, quantity: quantityProblem, price: priceProblem },
    ready: minutes.error === null && percent.error === null && !quantityProblem && !priceProblem,
  };
}

/** One number box of the usage entry: it keeps the typed text and says what is wrong right under it. */
export function UsageNumberBox({ label, placeholder, className = "desk-input", value, problem, onChange }: {
  label: string; placeholder?: string; className?: string; value: string; problem: string | null; onChange: (text: string) => void;
}) {
  const id = useId();
  return <div className="grid content-start gap-1">
    <input aria-label={label} className={className} placeholder={placeholder} type="number" min="0" step="any" value={shownBoxText(value)}
      aria-invalid={problem ? true : undefined} aria-describedby={problem ? id : undefined} onChange={event => onChange(boxText(event.target))} />
    {problem ? <p id={id} className="text-xs text-danger">{problem}</p> : null}
  </div>;
}
