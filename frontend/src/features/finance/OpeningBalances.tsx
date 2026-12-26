import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { Field } from "../../components/ui";
import { staffRequest } from "../../lib/api";
import { formatDate, localDateIn } from "../../lib/format";
import { formatMoney } from "../staff/paymentsApi";
import { amountProblem, normalizeDecimalAmount } from "../../lib/decimalAmount";
import { currencyExponent } from "../../lib/money";
import { financeError, type FinanceAccess } from "./financeApi";
import { LogoLoader } from "../../components/LogoLoader";
import { BoxArt } from "../../components/BoxSpinner";
import { useUnsavedForm } from "../../lib/unsavedWork";

export type OpeningBalance = { fy_start: string; currency: string; cash_amount: string; bank_amount: string; set_at: string };

const path = (id: number) => `/admin/makerspace/${id}/finance/opening-balances`;
const key = (id: number, fy: string) => ["finance", id, "opening-balances", fy] as const;

/**
 * Cash and bank balances a financial year starts from. Only finance staff for every area
 * see them; setting one appends a revision (the newest wins) and is audited by the server.
 */
export function OpeningBalances({ makerspaceId, access, timeZone }: {
  makerspaceId: number; access: FinanceAccess;
  /** The space's own zone (decision 627): the default year starts on the space's today, not UTC's. */
  timeZone?: string;
}) {
  const client = useQueryClient();
  const [fy, setFy] = useState("");
  const [form, setForm] = useState({ currency: "", cash_amount: "", bank_amount: "" });
  useUnsavedForm(form);
  const rows = useQuery({ queryKey: key(makerspaceId, fy),
    queryFn: () => staffRequest<OpeningBalance[]>(`${path(makerspaceId)}${fy ? `?fy=${fy}` : ""}`) });
  const save = useMutation({
    mutationFn: () => staffRequest<OpeningBalance>(path(makerspaceId), { method: "PUT", body: JSON.stringify({
      fy_start: fy || localDateIn(timeZone), currency: form.currency.trim().toLowerCase(),
      cash_amount: amounts.cash_amount, bank_amount: amounts.bank_amount }) }),
    onSuccess: () => { setForm({ currency: "", cash_amount: "", bank_amount: "" }); void client.invalidateQueries({ queryKey: ["finance", makerspaceId] }); },
  });
  // r4 F4 (decision 2326): each save is a whole new revision, so an empty Cash or Bank is refused, never 0.
  const currency = form.currency.trim();
  const amounts = { cash_amount: normalizeDecimalAmount(form.cash_amount, currencyExponent(currency)), bank_amount: normalizeDecimalAmount(form.bank_amount, currencyExponent(currency)) };
  const problem = (field: "cash_amount" | "bank_amount") => !form[field].trim()
    ? field === "cash_amount" ? t`Enter the cash amount. Use 0 for none.` : t`Enter the bank amount. Use 0 for none.`
    : amounts[field] === null ? amountProblem(currency || "USD") : undefined;
  const ready = /^[a-zA-Z]{3}$/.test(currency) && amounts.cash_amount !== null && amounts.bank_amount !== null;
  return <div className="grid min-w-0 gap-4">
    <p className="text-sm text-muted">{t`What the year started with, in cash and in the bank. Totals elsewhere count from these. A change adds a new revision; the old one stays on record.`}</p>
    <Field label={t`Financial year containing`} hint={t`Any date inside the year. Leave blank for the current year.`}>
      <input className="desk-input" type="date" value={fy} onChange={event => setFy(event.target.value)} /></Field>
    {rows.isLoading ? <LogoLoader label={t`Loading opening balances…`} size={48} className="min-h-16 py-3" /> : null}
    {rows.error ? <p role="alert" className="text-sm text-danger">{financeError(rows.error)}</p> : null}
    {rows.data && !rows.data.length ? <p className="text-sm text-muted">{t`No opening balances are set for this year.`}</p> : null}
    <ul className="grid gap-2">
      {(rows.data ?? []).map(row => <li key={row.currency} className="grid gap-1 rounded-lg border border-line bg-panel p-3 sm:grid-cols-[1fr_auto] sm:items-center">
        <div className="grid gap-1"><p className="font-semibold uppercase">{row.currency}</p>
          <p className="text-sm text-muted">{t`Year from ${ph({ start: formatDate(`${row.fy_start}T00:00:00`) })} · set ${ph({ set: formatDate(row.set_at) })}`}</p></div>
        <p className="tabular-nums">{t`Cash ${ph({ cash: formatMoney(row.cash_amount, row.currency) })} · Bank ${ph({ bank: formatMoney(row.bank_amount, row.currency) })}`}</p>
      </li>)}
    </ul>
    {access.record_everything ? <form className="grid gap-3 rounded-lg border border-line p-3" onSubmit={event => { event.preventDefault(); if (ready) save.mutate(); }}>
      <h3 className="title-section">{t`Set an opening balance`}</h3>
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label={t`Currency`}><input className="desk-input uppercase" required maxLength={3} placeholder={t`e.g. INR`} value={form.currency}
          onChange={event => setForm({ ...form, currency: event.target.value })} /></Field>
        <Field label={t`Cash`} error={form.cash_amount || form.bank_amount ? problem("cash_amount") : undefined}><input className="desk-input" inputMode="decimal" placeholder="0.00" value={form.cash_amount}
          onChange={event => setForm({ ...form, cash_amount: event.target.value })} /></Field>
        <Field label={t`Bank`} error={form.cash_amount || form.bank_amount ? problem("bank_amount") : undefined}><input className="desk-input" inputMode="decimal" placeholder="0.00" value={form.bank_amount}
          onChange={event => setForm({ ...form, bank_amount: event.target.value })} /></Field>
      </div>
      {save.error ? <p role="alert" className="text-sm text-danger">{financeError(save.error)}</p> : null}
      <div className="flex justify-end"><button type="submit" className="desk-button-primary" disabled={!ready || save.isPending}>
        {save.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Save opening balance`}</button></div>
    </form> : null}
  </div>;
}
