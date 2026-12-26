import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { Field, Modal } from "../../components/ui";
import { localDateIn } from "../../lib/format";
import { currencyExponent } from "../../lib/money";
import {
  DOMAIN_LABELS, EXPENSE_CATEGORIES, METHODS, RECEIPT_CATEGORIES, financeApi, financeError, invalidateFinance,
  uploadReceipt, words, type FinanceAccess,
} from "./financeApi";
import { BoxArt } from "../../components/BoxSpinner";
import { sendOnce } from "../staff/eventProgramme/useOperationId";
import { FinanceEventPicker } from "./FinanceEventPicker";

/** Record an expense or another receipt in an area the caller may record in. Append-only. */
export function LedgerEntryForm({ makerspaceId, access, onClose, timeZone, forEventId, forEventName }: {
  makerspaceId: number; access: FinanceAccess; timeZone?: string; onClose: () => void;
  /** Opened from an event's money: the entry starts as that event's expense. */
  forEventId?: number;
  /** That event's name, shown instead of a picker: the picker only loads the latest events. */
  forEventName?: string;
}) {
  const client = useQueryClient();
  const domains = access.record_everything ? Object.keys(DOMAIN_LABELS) : access.record_domains;
  const [kind, setKind] = useState<"expense" | "receipt">("expense");
  const [eventId, setEventId] = useState(forEventId ? String(forEventId) : "");
  const [form, setForm] = useState({ domain: forEventId ? "events" : domains[0] ?? "general", category: "to_buy", method: "cash", amount: "",
    currency: access.default_currency ?? "usd", entry_date: localDateIn(timeZone), description: "", counterparty: "", reference: "" });
  const [file, setFile] = useState<File | null>(null);
  const categories = kind === "expense" ? EXPENSE_CATEGORIES : RECEIPT_CATEGORIES;
  const exponent = currencyExponent(form.currency);
  const amountPattern = exponent ? `[0-9]+(\\.[0-9]{1,${exponent}})?` : "[0-9]+";
  const save = useMutation({
    // money-once: the same entry after a lost answer keeps its key and its uploaded receipt, so it is booked once.
    mutationFn: () => {
      const entry = { ...form, kind, event_id: form.domain === "events" && eventId ? Number(eventId) : undefined };
      return sendOnce(`ledger:${makerspaceId}`, [entry, file && [file.name, file.size, file.lastModified]],
        (key, receipt) => financeApi.createEntry(makerspaceId, { ...entry, ...receipt }, key),
        async () => ({ receipt_id: file ? await uploadReceipt(makerspaceId, file) : undefined }));
    },
    onError: () => invalidateFinance(client, makerspaceId), // a lost answer may have been saved, so the list is loaded again
    onSuccess: () => { invalidateFinance(client, makerspaceId); onClose(); },
  });
  const set = (name: keyof typeof form) => (event: { target: { value: string } }) => setForm({ ...form, [name]: event.target.value });
  return <Modal open busy={save.isPending} onClose={onClose} title={kind === "expense" ? t`Record an expense` : t`Record other income`}>
    <form className="grid gap-3" onSubmit={event => { event.preventDefault(); if (!save.isPending) save.mutate(); }}>
      <fieldset className="flex gap-4"><legend className="text-sm font-semibold">{t`Money`}</legend>
        {(["expense", "receipt"] as const).map(value => <label key={value} className="flex min-h-11 items-center gap-2">
          <input type="radio" name="kind" checked={kind === value} onChange={() => {
            setKind(value); setForm({ ...form, category: value === "expense" ? "to_buy" : "donation" });
          }} />{value === "expense" ? t`Paid out` : t`Received`}</label>)}
      </fieldset>
      <Field label={t`Area`}><select className="desk-input" value={form.domain} onChange={set("domain")}>
        {domains.map(domain => <option key={domain} value={domain}>{DOMAIN_LABELS[domain] ?? domain}</option>)}</select></Field>
      {form.domain !== "events" ? null : forEventId ? <p className="text-sm">{t({ id: "finance.event.forEvent",
        message: `For the event: ${ph({ eventName: forEventName ?? String(forEventId) })}` })}</p>
        : <FinanceEventPicker makerspaceId={makerspaceId} value={eventId} onChange={setEventId} />}
      <Field label={t`Category`}><select className="desk-input" value={form.category} onChange={set("category")}>
        {categories.map(category => <option key={category} value={category}>{words(category)}</option>)}</select></Field>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label={t`Amount`}><input className="desk-input" inputMode="decimal" required pattern={amountPattern} value={form.amount} onChange={set("amount")} /></Field>
        <Field label={t`Currency`}><input className="desk-input" required maxLength={3} value={form.currency} onChange={set("currency")} /></Field>
        <Field label={t`Method`}><select className="desk-input" value={form.method} onChange={set("method")}>
          {METHODS.map(method => <option key={method} value={method}>{words(method)}</option>)}</select></Field>
        <Field label={t`Date`}><input type="date" className="desk-input" required value={form.entry_date} onChange={set("entry_date")} /></Field>
      </div>
      <Field label={t`What it was for`}><input className="desk-input" required maxLength={300} value={form.description} onChange={set("description")} /></Field>
      <Field label={kind === "expense" ? t`Paid to (supplier)` : t`Received from`}><input className="desk-input" maxLength={150} value={form.counterparty} onChange={set("counterparty")} /></Field>
      <Field label={t`Reference (bill or transaction number)`}><input className="desk-input" maxLength={64} value={form.reference} onChange={set("reference")} /></Field>
      <Field label={t`Receipt photo or PDF (optional)`} hint={t`JPEG, PNG, WebP or PDF, up to 10 MB.`}><input type="file"
        accept="image/jpeg,image/png,image/webp,application/pdf" className="desk-input"
        onChange={event => setFile(event.target.files?.[0] ?? null)} /></Field>
      {save.error ? <p role="alert" className="text-sm text-danger">{financeError(save.error)}</p> : null}
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" className="desk-button-ghost" disabled={save.isPending} onClick={onClose}>{t`Cancel`}</button>
        <button type="submit" className="desk-button" disabled={save.isPending}>{save.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Record`}</button>
      </div>
    </form>
  </Modal>;
}
