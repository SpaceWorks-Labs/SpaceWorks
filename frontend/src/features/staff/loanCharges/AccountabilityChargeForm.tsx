import { ph, t } from "@lingui/core/macro";
import { useId, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { formatMoney } from "../paymentsApi";
import {
  chargeAccountability, chargeErrorMessage, invalidateLoanCharges, suggestionHint,
  type LoanAccountabilityChargeResult, type LoanAccountabilityRow,
} from "./loanChargesApi";
import { BoxArt } from "../../../components/BoxSpinner";
import { useUnsavedForm } from "../../../lib/unsavedWork";
import { typedAmount } from "../../../lib/decimalAmount";
import { currencyExponent } from "../../../lib/money";
import { readTypedAmount } from "../../../lib/typedNumber";

export function rowTitle(row: Pick<LoanAccountabilityRow, "issue_type" | "quantity" | "item_label">) {
  const label = row.item_label || t`Item`;
  const { quantity } = row;
  return row.issue_type === "missing" ? t`${label} · ${quantity} lost` : t`${label} · ${quantity} damaged`;
}

/**
 * Staff decide one damaged or lost item: the suggested amount, or No charge. An amount above
 * zero needs the return photo that recorded the item, so without one only No charge is offered.
 */
export function AccountabilityChargeForm({ makerspaceId, requestId, currency, row, onDone }: {
  makerspaceId: number; requestId: number; currency: string; row: LoanAccountabilityRow;
  onDone?: (result: LoanAccountabilityChargeResult) => void;
}) {
  const queryClient = useQueryClient();
  const ids = useId();
  const canCharge = row.has_return_photo;
  const [noCharge, setNoCharge] = useState(!canCharge || !(Number(row.suggested_amount) > 0));
  const [amount, setAmount] = useState(() => typedAmount(row.suggested_amount, currencyExponent(currency)));
  const [note, setNote] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const sent = useUnsavedForm([noCharge, amount, note]);
  // The shared reader (line-web-04b r6): "1.000" dollars is refused, never charged as 1; the suggestion is always fine.
  const read = readTypedAmount(amount, currency, row.suggested_amount);
  const mutation = useMutation({
    mutationFn: () => chargeAccountability(makerspaceId, requestId, row.id, noCharge ? "0" : read.state === "number" ? read.exact : "", note.trim()),
    onSuccess: (result) => { invalidateLoanCharges(queryClient, makerspaceId, requestId); onDone?.(result); },
    onError: () => invalidateLoanCharges(queryClient, makerspaceId, requestId),
  });
  const save = () => {
    const found = noCharge ? null : read.state !== "number" ? t`Enter an amount like 12.50, or choose No charge.`
      : read.value <= 0 ? t`Choose No charge instead of a zero amount.` : null;
    setProblem(found);
    if (!found) mutation.mutate(undefined, { onSuccess: sent });
  };
  const error = problem ?? (mutation.error ? chargeErrorMessage(mutation.error) : null);
  const shown = formatMoney(read.state === "number" ? read.exact : "0", currency);
  const saveLabel = noCharge ? t`Save: no charge` : t`Save charge of ${shown}`;

  return <form aria-label={rowTitle(row)} className="grid gap-3 rounded-xl border border-line p-4"
    onSubmit={event => { event.preventDefault(); save(); }}>
    <p className="text-sm font-semibold text-ink">{rowTitle(row)}</p>
    <fieldset className="grid gap-3" disabled={mutation.isPending}>
      <legend className="sr-only">{t`Charge for ${ph({ rowTitle: rowTitle(row) })}`}</legend>
      <label className="grid gap-1" htmlFor={`${ids}-amount`}>
        <span className="text-sm font-semibold text-ink">{t`Amount (${ph({ currency: currency.toUpperCase() })})`}</span>
        <input id={`${ids}-amount`} className="desk-input" inputMode="decimal" value={noCharge ? "0.00" : amount}
          disabled={noCharge || !canCharge} aria-invalid={Boolean(problem)}
          aria-describedby={problem ? `${ids}-hint ${ids}-error` : `${ids}-hint`}
          onChange={event => { setAmount(event.target.value); setProblem(null); }} />
        <span id={`${ids}-hint`} className="text-xs text-muted">{canCharge ? suggestionHint(row.suggested_source)
          : t`No return photo recorded this item, so it cannot be charged. Save No charge, or decide later.`}</span>
      </label>
      <label className="flex min-h-11 items-center gap-2 text-sm text-ink">
        <input type="checkbox" checked={noCharge} disabled={!canCharge}
          onChange={event => { setNoCharge(event.target.checked); setProblem(null); }} />
        {t`No charge`}</label>
      <label className="grid gap-1" htmlFor={`${ids}-note`}>
        <span className="text-sm font-semibold text-ink">{t`Note for the audit log (optional)`}</span>
        <textarea id={`${ids}-note`} className="desk-input min-h-16" maxLength={300} value={note}
          onChange={event => setNote(event.target.value)} />
      </label>
      {error ? <p id={`${ids}-error`} className="text-sm text-danger" role="alert">{error}</p> : null}
      <button className="desk-button-primary w-full sm:w-fit" type="submit">
        {mutation.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : saveLabel}
      </button>
    </fieldset>
  </form>;
}
