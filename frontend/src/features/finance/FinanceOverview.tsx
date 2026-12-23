import { t } from "@lingui/core/macro";
import { Trans } from "@lingui/react/macro";
import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Landmark } from "lucide-react";

import { Field } from "../../components/ui";
import { localDateIn } from "../../lib/format";
import { currencyExponent, formatMinorMoney, formatMoney, moneyToMilli } from "../../lib/money";
import { DOMAIN_LABELS, financeApi, financeError, financeKeys, type SummaryRow } from "./financeApi";
import { LiveStatus } from "../../components/ui/LiveStatus";

const MONEY = ["income", "other_income", "refunds", "expenses", "payouts"] as const;
const TOTAL_COLUMNS = [...MONEY, "net"] as const;
type Totals = Record<(typeof TOTAL_COLUMNS)[number], bigint | null>;

function signedMilli(amount: string): bigint | null {
  const text = String(amount);
  if (!text.startsWith("-")) return moneyToMilli(text);
  const magnitude = moneyToMilli(text.slice(1));
  return magnitude === null ? null : -magnitude;
}

function sumAmounts(...amounts: (bigint | null)[]): bigint | null {
  let sum = 0n;
  for (const amount of amounts) {
    if (amount === null) return null;
    sum += amount;
  }
  return sum;
}

function formatTotal(amount: bigint | null, currency: string): string {
  if (amount === null) return formatMinorMoney(null, currency);
  // Round once to the currency's minor unit. Older rows may carry finer precision.
  const step = 10n ** BigInt(3 - currencyExponent(currency));
  const magnitude = amount < 0n ? -amount : amount;
  const minor = (magnitude + step / 2n) / step;
  return formatMinorMoney(Number(amount < 0n ? -minor : minor), currency);
}

function totals(rows: SummaryRow[]) {
  const byKey = new Map<string, Totals>();
  for (const row of rows) {
    const current = byKey.get(row.currency) ?? { income: 0n, other_income: 0n, refunds: 0n, expenses: 0n, payouts: 0n, net: 0n };
    for (const name of TOTAL_COLUMNS) current[name] = sumAmounts(current[name], signedMilli(row[name]));
    byKey.set(row.currency, current);
  }
  return [...byKey.entries()];
}

/** Income versus spending, month by month and per area, for the areas the caller sees. */
export function FinanceOverview({ makerspaceId, timeZone }: { makerspaceId: number; timeZone?: string }) {
  const today = localDateIn(timeZone);
  const [from, setFrom] = useState(() => {
    const [year, month] = today.split("-").map(Number);
    return new Date(Date.UTC(year, month - 12, 1)).toISOString().slice(0, 10);
  });
  const [to, setTo] = useState(today);
  const validRange = Boolean(from && to && from <= to);
  const summary = useQuery({ queryKey: financeKeys.summary(makerspaceId, from, to),
    enabled: validRange, queryFn: () => financeApi.summary(makerspaceId, from, to) });
  const rows = useMemo(() => summary.data?.rows ?? [], [summary.data]);
  return <div className="grid min-w-0 gap-4">
    <div className="flex flex-wrap items-end gap-3">
      <Field label={t`From`}><input type="date" className="desk-input" value={from} max={to} onChange={event => setFrom(event.target.value)} /></Field>
      <Field label={t`To`}><input type="date" className="desk-input" value={to} min={from} onChange={event => setTo(event.target.value)} /></Field>
    </div>
    {!validRange ? <p className="text-sm text-muted">{t`Choose a start date and an end date on or after it.`}</p> : null}
    {summary.isLoading ? <LiveStatus className="text-sm text-muted">{t`Adding up the money…`}</LiveStatus> : null}
    {summary.error ? <p role="alert" className="text-sm text-danger">{financeError(summary.error)}</p> : null}
    <div className="grid gap-3 sm:grid-cols-2">
      {totals(rows).map(([currency, value]) => {
        // Each line one message with a named amount, the label and value inside it (line-web-02-r2 F7).
        const code = currency.toUpperCase();
        const incoming = formatTotal(sumAmounts(value.income, value.other_income), currency);
        const outgoing = formatTotal(sumAmounts(value.refunds, value.expenses, value.payouts), currency);
        const net = formatTotal(value.net, currency);
        return <article key={currency} className="grid gap-1 rounded-xl border border-line bg-panel p-4">
          <h3 className="flex items-center gap-2 text-sm font-semibold"><Landmark aria-hidden="true" size={16} />{t`${code} in this range`}</h3>
          <p className="text-sm"><Trans>In: <strong>{incoming}</strong></Trans></p>
          <p className="text-sm"><Trans>Out: <strong>{outgoing}</strong></Trans></p>
          <p className="text-sm"><Trans>Net: <strong className={value.net !== null && value.net < 0n ? "text-danger" : ""}>{net}</strong></Trans></p>
        </article>;
      })}
    </div>
    {summary.data && !rows.length ? <p className="text-sm text-muted">{t`No money moved in this range for the areas you see.`}</p> : null}
    {rows.length ? <div role="region" aria-label={t`Income and spending by month and area`} tabIndex={0}
      className="overflow-x-auto rounded-xl border border-line focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus">
      <table className="w-full min-w-[44rem] text-sm">
        <caption className="sr-only">{t`Income and spending by month and area`}</caption>
        <thead><tr className="text-left text-muted">
          <th scope="col" className="p-2">{t`Month`}</th><th scope="col" className="p-2">{t`Area`}</th>
          <th scope="col" className="p-2 text-right">{t`Charges collected`}</th><th scope="col" className="p-2 text-right">{t`Other income`}</th>
          <th scope="col" className="p-2 text-right">{t`Refunds`}</th><th scope="col" className="p-2 text-right">{t`Expenses`}</th>
          <th scope="col" className="p-2 text-right">{t`Payouts`}</th><th scope="col" className="p-2 text-right">{t`Net`}</th>
        </tr></thead>
        <tbody>{rows.map(row => <tr key={`${row.month}-${row.domain}-${row.machine_type}-${row.currency}`} className="border-t border-line">
          <td className="p-2">{row.month}</td>
          <td className="p-2">{DOMAIN_LABELS[row.domain] ?? row.domain}{row.machine_type ? ` · ${row.machine_type}` : ""}</td>
          {MONEY.map(name => <td key={name} className="p-2 text-right tabular-nums">{formatMoney(row[name], row.currency)}</td>)}
          <td className="p-2 text-right font-semibold tabular-nums">{formatMoney(row.net, row.currency)}</td>
        </tr>)}</tbody>
      </table>
    </div> : null}
  </div>;
}
