import { formatLocale, knownZone } from "../../lib/format";
import { t } from "@lingui/core/macro";
import type { ReactNode } from "react";
import { Card, EmptyState, ListRow, ProgressBar, StatCard } from "../../components/ui";

type ChartRow = { label: string; value: number };
export type StatTone = "blue" | "yellow" | "mint" | "emphasis";
export function StatTile({ label, value }: { label: string; value: number | string; tone?: StatTone }) {
  return <StatCard label={label} value={value} />;
}
export function Section({ title, children }: { title: string; children: ReactNode }) {
  return <Card><h2 className="title-panel mb-6">{title}</h2><div className="grid gap-6">{children}</div></Card>;
}
export function CompactList({ rows, empty }: { rows: { label: string; value: string }[]; empty: string }) {
  if (!rows.length) return <EmptyState message={empty} />;
  return <div className="mt-3 grid gap-3">{rows.map((row, index) => <ListRow key={`${row.label}-${index}`} title={row.label} right={<span className="text-sm tabular-nums text-muted">{row.value}</span>} />)}</div>;
}
export function BarChart({ rows, valueLabel }: { rows: ChartRow[]; valueLabel: string }) {
  const maximum = Math.max(...rows.map(row => row.value), 0);
  if (!rows.length || maximum <= 0) return <EmptyState message={t`No chart data yet. Activity will appear as jobs are recorded.`} />;
  // The bars are decoration for sighted readers; the table is the accessible fallback (a11y floor).
  return <div className="grid gap-4"><div aria-hidden="true" className="grid gap-4">{rows.map(row => <div key={row.label} className="grid gap-2">
    <div className="flex justify-between gap-3 text-sm"><span className="min-w-0 break-words">{row.label}</span><span className="shrink-0 tabular-nums text-muted">{formatNumber(row.value)} {valueLabel}</span></div>
    <ProgressBar value={row.value / maximum} label={`${row.label}: ${formatNumber(row.value)} ${valueLabel}`} />
  </div>)}</div>
    <table className="sr-only"><thead><tr><th scope="col">{t`Period`}</th><th scope="col">{t`Amount (${valueLabel})`}</th></tr></thead>
      <tbody>{rows.map(row => <tr key={row.label}><th scope="row">{row.label}</th><td>{formatNumber(row.value)}</td></tr>)}</tbody></table>
  </div>;
}
export function formatNumber(value: number) { return new Intl.NumberFormat(formatLocale(), { maximumFractionDigits: 1 }).format(value); }
export function formatDate(value: string, timeZone?: string) { return new Date(value).toLocaleDateString(formatLocale(), { month: "short", day: "numeric", year: "numeric", timeZone: knownZone(timeZone) }); }
