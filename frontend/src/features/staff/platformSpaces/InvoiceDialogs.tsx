import { ph, t } from "@lingui/core/macro";
import { useQuery } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { Field } from "../../../components/ui";
import { toast } from "../../../components/ui/toastStore";
import { ActionDialog, actionFieldErrors } from "./ActionDialog";
import { formatMoney, useInvoiceAction, type HostingInvoice } from "./plansApi";
import { healthKey, listSpaceHealth } from "./spacesApi";
import { currencyExponent, minorToDecimal } from "../../../lib/money";
import { localDateIn } from "../../../lib/format";
import { amountProblem } from "../../../lib/decimalAmount";
import { boxText, readTypedAmount, shownBoxText } from "../../../lib/typedNumber";
import { useDebouncedValue } from "../../../lib/useDebouncedValue";
import { SearchField } from "../../../components/ui/SearchField";

// The person's own calendar day: the UTC day is still yesterday in India until 05:30 (screens-04 F21).
const today = () => localDateIn();
const METHODS = () => [["bank_transfer", t`Bank transfer`], ["cash", t`Cash`], ["cheque", t`Cheque`], ["card_offline", t`Card (offline)`], ["other", t`Other`]];
const MAX_AMOUNT_MINOR = 2_147_483_647;
const CREATE_FIELDS = ["makerspace_id", "amount_minor", "currency", "due_on", "period_start", "period_end", "description"];

export function CreateInvoiceDialog({ onClose }: { onClose: () => void }) {
  const action = useInvoiceAction();
  const submitting = useRef(false);
  const operation = useRef<{ signature: string; key: string } | null>(null);
  // UX-D P1: the list is paginated (24 a page), so a name search reaches every space, not only the first page.
  const [search, setSearch] = useState("");
  const term = useDebouncedValue(search.trim(), 300);
  const spaces = useQuery({ queryKey: [...healthKey, "", term, 1], queryFn: () => listSpaceHealth({ search: term, page: 1 }) });
  const [form, setForm] = useState({ space: "", spaceName: "", amount: "", currency: "USD", description: "", due: today(), start: "", end: "" });
  const shown = spaces.data?.results ?? [];
  const total = spaces.data?.count ?? 0;
  const set = (key: keyof typeof form, value: string) => setForm(current => ({ ...current, [key]: value }));
  const currency = form.currency.toUpperCase();
  // line-web-04b r6: the shared reader refuses more decimals than the currency has; before, "1.005" was billed as 1.01.
  const typed = readTypedAmount(form.amount, currency, null, "en-US");
  const amount = typed.state === "number" ? typed.value : Number.NaN;
  const maximum = minorToDecimal(MAX_AMOUNT_MINOR, currency);
  const amountMinor = Math.round(amount * 10 ** currencyExponent(currency));
  const overMaximum = amount > Number(maximum) || amountMinor > MAX_AMOUNT_MINOR;
  const validAmount = typed.state === "number" && amountMinor > 0 && !overMaximum;
  const canSubmit = Boolean(form.space) && validAmount && /^[A-Z]{3}$/.test(currency) && form.description.trim() !== "" && Boolean(form.due);
  const fieldError = actionFieldErrors(action.error, CREATE_FIELDS).on;
  const amountError = form.amount && !validAmount
    ? typed.state === "unreadable" ? amountProblem(currency, "en-US") : overMaximum ? t`Enter an amount up to ${ph({ maxAmountMinor: formatMoney(MAX_AMOUNT_MINOR, currency) })}.` : t`Enter a positive invoice amount.`
    : fieldError("amount_minor");
  return <ActionDialog title={t`New invoice`} confirmLabel={t`Create invoice`} pending={action.isPending} error={action.error} canSubmit={canSubmit}
    fields={CREATE_FIELDS}
    message={t`The Space Manager sees it under Usage & limits and can pay it online when online billing is on.`} onCancel={onClose}
    onSubmit={() => {
      if (submitting.current) return;
      submitting.current = true;
      const body = { makerspace_id: Number(form.space), amount_minor: amountMinor,
        currency, description: form.description.trim(), due_on: form.due,
        ...(form.start ? { period_start: form.start } : {}), ...(form.end ? { period_end: form.end } : {}) };
      const signature = JSON.stringify(body);
      if (operation.current?.signature !== signature) operation.current = { signature, key: crypto.randomUUID() };
      action.mutate({ path: "", body, operationKey: operation.current.key },
      { onSuccess: () => { toast(t`Invoice created.`); onClose(); }, onSettled: () => { submitting.current = false; } });
    }}>
    <Field label={t`Find a space`} hint={total > shown.length ? t`Showing ${ph({ shownCount: shown.length })} of ${total} spaces. Type part of a name to find the others.` : undefined}>
      <SearchField className="desk-input" value={search} onChange={event => setSearch(event.target.value)} />
    </Field>
    <Field label={t`Space`} error={fieldError("makerspace_id") ?? (spaces.isError ? t`Couldn't load spaces. Close this and try again.` : undefined)}>
      <select className="desk-input" value={form.space} onChange={event => setForm(current => ({ ...current, space: event.target.value,
        spaceName: event.target.selectedOptions[0]?.text ?? "" }))}>
        <option value="">{spaces.isLoading ? t`Loading…` : t`Choose a space`}</option>
        {form.space && !shown.some(space => String(space.id) === form.space) ? <option value={form.space}>{form.spaceName}</option> : null}
        {shown.map(space => <option key={space.id} value={space.id}>{space.name}</option>)}
      </select>
    </Field>
    <div className="grid gap-4 sm:grid-cols-2">
      <Field label={t`Amount`} error={amountError}><input className="desk-input" type="number" min={0} max={maximum} step="any" value={shownBoxText(form.amount)} onChange={event => set("amount", boxText(event.target))} /></Field>
      <Field label={t`Currency`} error={fieldError("currency")}><input className="desk-input" maxLength={3} value={form.currency} onChange={event => set("currency", event.target.value)} /></Field>
      <Field label={t`Due on`} error={fieldError("due_on")}><input className="desk-input" type="date" value={form.due} onChange={event => set("due", event.target.value)} /></Field>
      <Field label={t`Period start (optional)`} error={fieldError("period_start")}><input className="desk-input" type="date" value={form.start} onChange={event => set("start", event.target.value)} /></Field>
      <Field label={t`Period end (optional)`} error={fieldError("period_end")}><input className="desk-input" type="date" value={form.end} onChange={event => set("end", event.target.value)} /></Field>
    </div>
    <Field label={t`Description`} error={fieldError("description")}><input className="desk-input" value={form.description} onChange={event => set("description", event.target.value)} /></Field>
  </ActionDialog>;
}

export function RecordPaymentDialog({ invoice, onClose }: { invoice: HostingInvoice; onClose: () => void }) {
  const action = useInvoiceAction();
  const [form, setForm] = useState({ method: "bank_transfer", reference: "", received: today(), note: "" });
  const set = (key: keyof typeof form, value: string) => setForm(current => ({ ...current, [key]: value }));
  const [closePage, setClosePage] = useState(false);
  return <ActionDialog title={t`Record payment for ${ph({ invoiceNumber: invoice.number })}`} confirmLabel={t`Record payment`} pending={action.isPending} error={action.error}
    canSubmit={form.reference.trim() !== "" && Boolean(form.received) && (!invoice.page_open || closePage)} onCancel={onClose}
    message={t`${ph({ amountMinor: formatMoney(invoice.amount_minor, invoice.currency) })} from ${ph({ makerspaceName: invoice.makerspace_name })}, received outside the online rail. The receipt cannot be edited later.`}
    onSubmit={() => action.mutate({ path: `${invoice.id}/record-payment`, body: { method: form.method, reference: form.reference.trim(),
      received_on: form.received, ...(form.note.trim() ? { note: form.note.trim() } : {}), ...(closePage ? { close_open_page: true } : {}) } }, { onSuccess: () => { toast(t`Payment recorded.`); onClose(); } })}>
    <Field label={t`Method`}>
      <select className="desk-input" value={form.method} onChange={event => set("method", event.target.value)}>
        {METHODS().map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </select>
    </Field>
    <Field label={t`Reference`} hint={t`A bank reference, receipt or cheque number.`}><input className="desk-input" value={form.reference} onChange={event => set("reference", event.target.value)} /></Field>
    <Field label={t`Received on`}><input className="desk-input" type="date" value={form.received} onChange={event => set("received", event.target.value)} /></Field>
    <Field label={t`Note (optional)`}><input className="desk-input" value={form.note} onChange={event => set("note", event.target.value)} /></Field>
    {invoice.page_open ? <label className="flex items-start gap-2 text-sm">
      <input type="checkbox" checked={closePage} onChange={event => setClosePage(event.target.checked)} />
      <span>{t`An online payment page is open, so money may still arrive through it. Close the page and record this payment. A second payment is shown here with a refund button.`}</span>
    </label> : null}
  </ActionDialog>;
}

export function VoidInvoiceDialog({ invoice, onClose }: { invoice: HostingInvoice; onClose: () => void }) {
  const action = useInvoiceAction();
  return <ActionDialog title={t`Void ${ph({ invoiceNumber: invoice.number })}`} confirmLabel={t`Void invoice`} tone="danger" pending={action.isPending} error={action.error}
    reason={{ label: t`Reason`, min: 3, max: 300 }} onCancel={onClose}
    message={t`${ph({ makerspaceName: invoice.makerspace_name })} no longer owes ${ph({ amountMinor: formatMoney(invoice.amount_minor, invoice.currency) })} for this invoice.`}
    onSubmit={reason => action.mutate({ path: `${invoice.id}/void`, body: { reason } }, { onSuccess: () => { toast(t`Invoice voided.`); onClose(); } })} />;
}
