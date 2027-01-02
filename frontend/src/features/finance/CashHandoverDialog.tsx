import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";

import { Field, Modal } from "../../components/ui";
import { StructuredApiError } from "../../lib/api";
import { amountProblem, typedAmount, typedToMinor } from "../../lib/decimalAmount";
import { currencyExponent, formatMoney, minorToDecimal } from "../../lib/money";
import { collectionApi, type CashHandoverResult } from "./collectionApi";
import { localToday } from "./collectionSheetRows";
import { BoxArt } from "../../components/BoxSpinner";
import { useUnsavedWork } from "../../lib/unsavedWork";
import { sendOnce } from "../staff/eventProgramme/useOperationId";

/** `cash_in_hand` is "" when the caller cannot read the totals (a cash desk recording its own hand-over, decision 1115). */
export type Holder = { collector_id: number; collector: string; currency: string; cash_in_hand: string };

/** The currency code named, not upper-cased inside the message (line-web-02-r2 F7). */
function amountLabel(code: string) {
  const currency = code.toUpperCase();
  return t`Amount (${currency})`;
}

function handoverError(error: unknown) {
  if (error instanceof StructuredApiError) {
    if (error.code === "collector_invalid") return t`This person no longer records payments in this space, so a hand-over can't be recorded for them.`;
    if (error.status === 404) return t`Hand-overs need the collection sheet switched on for this space.`;
    return error.detail || error.message;
  }
  return error instanceof Error && error.message ? error.message : t`Something went wrong. Try again.`;
}

/** Parity O-B3: cash a collector passed to the treasurer or the bank. A ledger transfer, never spending. */
export function CashHandoverDialog({ makerspaceId, holder, onClose, onDone, onFailed, timeZone }: {
  makerspaceId: number; holder: Holder; timeZone?: string; onClose: () => void; onDone: (result: CashHandoverResult) => void;
  /** After a failed send: the answer may only be lost, so the figures are loaded again. */
  onFailed?: () => void;
}) {
  const today = localToday(undefined, timeZone);
  const held = Number(holder.cash_in_hand);
  const [amount, setAmount] = useState(held > 0 ? typedAmount(held.toFixed(currencyExponent(holder.currency)), currencyExponent(holder.currency)) : "");
  const [date, setDate] = useState(today);
  const [note, setNote] = useState("");
  useUnsavedWork(note !== "");
  const minor = typedToMinor(amount, holder.currency);
  const amountError = !amount.trim() ? undefined : minor === null ? amountProblem(holder.currency) : minor <= 0
    ? t`Enter an amount above zero with at most ${ph({ currencyExponent: currencyExponent(holder.currency) })} decimals.` : undefined;
  const dateError = date > today ? t`A hand-over can't be dated in the future.` : undefined;
  const save = useMutation({
    mutationFn: () => {
      const input = { collector_id: holder.collector_id, amount: minorToDecimal(minor, holder.currency),
        currency: holder.currency, entry_date: date || undefined, note: note.trim() };
      return sendOnce(`cash-handover:${makerspaceId}`, input, key => collectionApi.handover(makerspaceId, input, key)); // money-once
    },
    onSuccess: onDone,
    onError: onFailed,
  });
  const ready = Boolean(minor && minor > 0 && !dateError && date);
  return <Modal open busy={save.isPending} onClose={() => { if (!save.isPending) onClose(); }} title={t`Cash handed over by ${ph({ collector: holder.collector })}`}>
    <form className="grid gap-3" onSubmit={(event) => { event.preventDefault(); if (ready && !save.isPending) save.mutate(); }}>
      <p className="text-sm text-muted">{holder.cash_in_hand === ""
        ? t`The hand-over is kept in the finance ledger as a transfer, not as spending, and lowers your cash in hand.`
        : t`On record they hold ${ph({ held: formatMoney(holder.cash_in_hand, holder.currency) })}. The hand-over is kept in the finance ledger as a transfer, not as spending, and lowers their cash in hand.`}</p>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label={amountLabel(holder.currency)} error={amountError}
          hint={minor && holder.cash_in_hand !== "" && Number(minorToDecimal(minor, holder.currency)) > held ? t`More than they hold on record; their figure will go below zero.` : undefined}>
          <input className="desk-input tabular-nums" inputMode="decimal" value={amount} onChange={(event) => setAmount(event.target.value)} />
        </Field>
        <Field label={t`Handed over on`} error={dateError}>
          <input type="date" className="desk-input" max={today} value={date} onChange={(event) => setDate(event.target.value)} />
        </Field>
      </div>
      <Field label={t`Note (optional)`} hint={t`For example who received it, or the bank deposit slip number.`}>
        <input className="desk-input" maxLength={200} value={note} onChange={(event) => setNote(event.target.value)} />
      </Field>
      {save.error ? <p role="alert" className="text-sm text-danger">{handoverError(save.error)}</p> : null}
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" className="desk-button-ghost" disabled={save.isPending} onClick={onClose}>{t`Cancel`}</button>
        <button type="submit" className="desk-button-primary" disabled={!ready || save.isPending}>
          {save.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Record hand-over`}</button>
      </div>
    </form>
  </Modal>;
}
