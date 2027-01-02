import { formatLocale, knownZone, localDateIn } from "../../../lib/format";
import { t } from "@lingui/core/macro";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useContext, useState, type ReactNode } from "react";
import { StaffListContext } from "../StaffListContext";

import { DashboardLayout } from "../../../components/layouts";
import { EmptyState, StatCard } from "../../../components/ui";
import { shopMoney } from "../../shop/shopApi";
import { staffShopError, staffShopKeys } from "./staffShopApi";
import { CHANNEL_LABELS, fetchReport, type ShopCurrencyReport } from "./staffShopOrdersApi";
import { paymentMethodLabel } from "../../../lib/money";
import { isRetryable, StructuredApiError } from "../../../lib/api/errors";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { ScrollRegion } from "../../../components/ui/ScrollRegion";

const iso = (date: Date) => `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
const monthName = (month: string) => {
  const [year, number] = month.split("-").map(Number);
  return year && number ? new Date(year, number - 1, 1).toLocaleDateString(formatLocale(), { month: "short", year: "numeric" }) : month;
};

function Table({ caption, head, rows }: { caption: string; head: string[]; rows: ReactNode[][] }) {
  return <ScrollRegion label={caption} className="rounded-xl border border-line bg-panel p-4"><table className="w-full text-sm">
    <caption className="sr-only">{caption}</caption>
    <thead><tr className="border-b border-line text-left text-muted">{head.map((cell, index) =>
      <th key={cell} scope="col" className={`py-2 ${index ? "text-right" : ""}`}>{cell}</th>)}</tr></thead>
    <tbody>{rows.map((row, index) => <tr key={index} className="border-b border-line last:border-0">{row.map((cell, at) =>
      <td key={at} className={`py-2 ${at ? "text-right tabular-nums" : ""}`}>{cell}</td>)}</tr>)}</tbody>
  </table></ScrollRegion>;
}

function CurrencyReport({ report }: { report: ShopCurrencyReport }) {
  const money = (value: string) => shopMoney(value, report.currency);
  const { totals } = report;
  const breakdowns = [
    { title: t`By channel`, head: [t`Channel`, t`Orders`, t`Sales`],
      rows: report.by_channel.map(row => [CHANNEL_LABELS()[row.channel] ?? row.channel, row.orders, money(row.sales)]) },
    { title: t`By payment method`, head: [t`Method`, t`Amount`],
      rows: report.by_method.map(row => [paymentMethodLabel(row.method) /* the one wording of a method (line-web-04a-r6 F4) */, money(row.amount)]) },
    { title: t`By month`, head: [t`Month`, t`Sales`, t`Refunds`],
      rows: report.by_month.map(row => [monthName(row.month), money(row.sales), money(row.refunds)]) },
    { title: t`Best sellers`, head: [t`Item`, t`Quantity`, t`Sales`],
      rows: report.top_items.map(row => [row.label, row.quantity, money(row.sales)]) },
  ];
  return <div className="grid gap-5">
    <div className="sw-stats">
      <StatCard label={t`Orders`} value={totals.orders} />
      <StatCard label={t`Sales`} value={money(totals.sales)} />
      <StatCard label={t`Refunds`} value={money(totals.refunds)} tone={Number(totals.refunds) > 0 ? "attention" : "neutral"} />
      <StatCard label={t`Net`} value={money(totals.net)} />
      {Number(totals.tax) > 0 ? <StatCard label={t`Tax included`} value={money(totals.tax)} /> : null}
    </div>
    {breakdowns.map(({ title, head, rows }) => <div key={title} className="grid gap-2">
      <h3 className="title-section">{title}</h3>
      {rows.length ? <Table caption={title} head={head} rows={rows} /> : <EmptyState message={t`Nothing in this period.`} />}
    </div>)}
  </div>;
}

/** Shop takings for a date range: sales, refunds and tax, by channel, payment method and month, and the best sellers. */
export function ShopReports({ makerspaceId, unitLimited = false }: { makerspaceId: number; unitLimited?: boolean }) {
  // "Today" and the first month are the space's days, as the report's are (space-clock-r2 F5).
  const todayInSpace = localDateIn(knownZone(useContext(StaffListContext).makerspace?.timezone));
  const [year, month] = todayInSpace.split("-").map(Number);
  const [from, setFrom] = useState(() => iso(new Date(year, month - 3, 1)));
  const [to, setTo] = useState(todayInSpace);
  const valid = Boolean(from && to && from <= to);
  const query = useQuery({ queryKey: staffShopKeys.report(makerspaceId, from, to), queryFn: () => fetchReport(makerspaceId, from, to),
    enabled: valid && !unitLimited, placeholderData: keepPreviousData });
  const reports = valid && !query.error ? query.data?.by_currency : undefined;
  const legacyReport = valid && !query.error && query.data && !reports;
  const empty = { message: t`Nothing in this period.` };
  if (unitLimited || (query.error instanceof StructuredApiError && query.error.code === "unit_scope_forbids")) return <DashboardLayout
    header={{ eyebrow: t`Shop`, title: t`Shop reports` }} state={{ status: "ready" }} stats={[]} main={[]}
    callout={{ size: "inline", tone: "warn", lead: t`This report covers the whole space, and your access is limited to part of it. Ask a manager of the whole space.` }} />;
  // The date range stays usable whatever the query does, so a failed or empty range can always be changed.
  return <DashboardLayout header={{ eyebrow: t`Shop`, title: t`Shop reports`, subtitle: t`Online orders and desk sales in the chosen period.` }}
    state={valid && query.isPending ? { status: "loading" } : { status: "ready" }}
    callout={!valid ? { size: "inline", tone: "warn", lead: t`Choose a start date on or before the end date.` }
      : query.error ? { size: "inline", tone: "danger", lead: staffShopError(query.error), action: isRetryable(query.error) ? { label: t`Try again`, onClick: () => { void query.refetch(); } } : undefined }
      : legacyReport ? { size: "inline", tone: "warn", lead: t`Shop totals by currency are unavailable.` } : undefined}
    progress={<div className="flex flex-wrap items-end gap-3">
      <label className="grid gap-1 text-sm font-semibold">{t`From`}<input className="desk-input min-h-11 font-normal" type="date" value={from}
        onChange={event => setFrom(event.target.value)} /></label>
      <label className="grid gap-1 text-sm font-semibold">{t`To`}<input className="desk-input min-h-11 font-normal" type="date" value={to}
        onChange={event => setTo(event.target.value)} /></label>
      {query.isFetching && reports ? <LiveStatus as="span" className="min-h-11 py-3 text-sm text-muted">{t`Updating…`}</LiveStatus> : null}
      {reports?.length === 0 ? <EmptyState {...empty} /> : null}
    </div>}
    stats={[]}
    main={(reports ?? []).map(report => ({ title: report.currency.toUpperCase(), empty, content: <CurrencyReport report={report} /> }))} />;
}
