import { formatDate, formatDateTime, formatLocale, formatNumber } from "../../../../lib/format";
import { t } from "@lingui/core/macro";
import { useId, useState, type ReactNode } from "react";
import type { ChartData, ChartSeries } from "./chartSpec";
import { CasedLine } from "./CasedLine";
import { focusClass, seriesColor, seriesDash } from "./chartStyle";

export type ChartProps = { title: string; data: ChartData };
export const valueText = (value: number, series: ChartSeries) => `${new Intl.NumberFormat(formatLocale(), { maximumFractionDigits: 3 }).format(value)} ${series.currency ?? ""} ${series.unit}`.trim();

/** A report's time bucket in the reader's format. Buckets are UTC, so they are read in UTC: a day never shifts. */
export function chartTimeText(at: string | number, withTime = new Date(at).getTime() % 86_400_000 !== 0): string {
  return withTime ? formatDateTime(at, { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" }) : formatDate(at, { dateStyle: "medium", timeZone: "UTC" });
}

/** Keyboard users can scroll the chart or open its data without individual SVG tab stops. */
export function ChartFrame({ title, data, children }: ChartProps & { children: ReactNode }) {
  const id = useId();
  const [table, setTable] = useState(false);
  return <figure aria-labelledby={`${id}-caption`} className="min-w-0 space-y-3 text-ink">
    <figcaption id={`${id}-caption`} className="text-sm font-semibold">{title}</figcaption>
    <p className="text-sm text-muted">{data.summary}</p>
    {!data.series.length ? <p>{t`No chart data.`}</p> : <>
      <div role="region" aria-labelledby={`${id}-caption`} tabIndex={0} className={`overflow-x-auto ${focusClass}`}>{children}</div>
      <button type="button" className={`desk-button ${focusClass}`} aria-expanded={table} aria-controls={`${id}-table`} onClick={() => setTable(!table)}>
        {table ? t`Hide table` : t`Show as table`}
      </button>
      {table && <div id={`${id}-table`} className="overflow-x-auto">
        <table tabIndex={0} className={`w-full text-left text-sm ${focusClass}`}>
          <caption>{t`${title} data`}</caption>
          <thead><tr>{[t`Series`, data.xLabel, t`Value`, t`Unit`, t`Currency`, t`Partition`].map((header) => <th key={header} scope="col" className="p-2">{header}</th>)}</tr></thead>
          <tbody>{data.series.flatMap((series) => series.points.map((point, index) => <tr key={`${series.id}-${index}`}>
            <th scope="row" className="p-2">{series.label}</th><td className="p-2">{data.xKind === "time" && !point.other ? chartTimeText(point.x) : point.label}</td>
            <td className="p-2 tabular-nums">{formatNumber(point.value, { maximumFractionDigits: 3 })}</td><td className="p-2">{series.unit}</td>
            <td className="p-2">{series.currency ?? "—"}</td><td className="p-2">{series.partition ?? "—"}</td>
          </tr>))}</tbody>
        </table>
      </div>}
    </>}
  </figure>;
}

export function ChartLegend({ series }: { series: ChartSeries[] }) {
  return <ul aria-label={t`Series legend`} className="flex flex-wrap gap-4 text-sm">{series.map((item, index) => <li key={item.id} className="flex items-center gap-2">
    <svg width="28" height="12" aria-hidden="true"><CasedLine points="0,6 28,6" color={seriesColor(item.id)} dash={seriesDash(item.id)} /></svg>
    {index + 1}. {item.label} ({[item.currency, item.unit].filter(Boolean).join(" ")})
  </li>)}</ul>;
}
