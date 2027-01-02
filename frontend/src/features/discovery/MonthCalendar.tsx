import type { AnchorHTMLAttributes } from "react";
import { useInRouterContext, useLocation } from "react-router-dom";
import { RouteLink } from "../../components/ui/RouteLink";
import { formatDate, formatLocale } from "../../lib/format";
import { dayStart } from "./calendarDates";

export type CalendarEntry = { id: string; startsAt: string; endsAt: string; label: string; href?: string };

function CalendarHashLink({ href, ...props }: AnchorHTMLAttributes<HTMLAnchorElement>) {
  const { pathname, search } = useLocation();
  return <RouteLink href={`${pathname}${search}${href}`} {...props} />;
}

type WeekInfo = { firstDay: number };
/** The locale's first day of the week as a JS weekday (0 = Sunday); Monday when the runtime cannot say. */
function firstWeekday(locale: string) {
  try {
    const info = new Intl.Locale(locale) as Intl.Locale & { getWeekInfo?: () => WeekInfo; weekInfo?: WeekInfo };
    return ((info.getWeekInfo?.() ?? info.weekInfo)?.firstDay ?? 1) % 7;
  } catch { return 1; }
}

/** A semantic table, not an interactive ARIA grid: each event link is a normal
 * keyboard target. Intervals appear on every local day they overlap.
 */
export function MonthCalendar({ month, entries, label, timeZone = "UTC" }: { month: string; entries: CalendarEntry[]; label: string; timeZone?: string }) {
  const inRouter = useInRouterContext();
  const [year, number] = month.split("-").map(Number);
  const start = new Date(Date.UTC(year, number - 1, 1));
  const days = new Date(Date.UTC(year, number, 0)).getUTCDate();
  const first = firstWeekday(formatLocale());
  const offset = (start.getUTCDay() - first + 7) % 7;
  const cells = Array.from({ length: Math.ceil((offset + days) / 7) * 7 }, (_, index) => index - offset + 1);
  const weekday = new Intl.DateTimeFormat(formatLocale(), { weekday: "short", timeZone: "UTC" });
  // The month grid needs ~640px; on phones it scrolls inside this focusable region, never the page.
  return <div className="mb-5 overflow-x-auto rounded-xl border border-line bg-panel focus-visible:outline-2 focus-visible:outline-focus" tabIndex={0} role="region" aria-label={label}>
    <table className="w-full min-w-[640px] table-fixed text-sm">
      <caption className="p-3 text-start font-semibold">{label} · {start.toLocaleDateString(formatLocale(), { month: "long", year: "numeric", timeZone: "UTC" })} ({timeZone})</caption>
      <thead><tr>{Array.from({ length: 7 }, (_, index) => <th scope="col" className="border border-line p-2" key={index}>{weekday.format(new Date(Date.UTC(2026, 0, 4 + (first + index) % 7)))}</th>)}</tr></thead>
      <tbody>{Array.from({ length: cells.length / 7 }, (_, row) => <tr key={row}>{cells.slice(row * 7, row * 7 + 7).map((day, index) => {
        if (day < 1 || day > days) return <td key={index} className="border border-line bg-surface" />;
        const date = dayStart(year, number, day, timeZone);
        const next = dayStart(year, number, day + 1, timeZone);
        const items = entries.filter((entry) => {
          const startAt = new Date(entry.startsAt);
          const endAt = new Date(entry.endsAt);
          return startAt < next && (endAt <= startAt ? startAt >= date : endAt > date);
        });
        return <td className="h-24 border border-line p-2 align-top" key={index}>
          <span aria-hidden="true" className="tabular-nums text-muted">{day}</span>
          <span className="sr-only">{formatDate(date, { dateStyle: "full", timeZone })}</span>
          <ul className="mt-1 space-y-1">{items.map((entry) => {
            const Link = inRouter && entry.href?.startsWith("#") ? CalendarHashLink : RouteLink;
            return <li className="break-words" key={entry.id}>
              {entry.href ? <Link href={entry.href} className="inline-flex min-h-11 items-center text-brand-ink underline focus-visible:outline-2 focus-visible:outline-focus">{entry.label}</Link> : <span>{entry.label}</span>}
            </li>;
          })}</ul>
        </td>;
      })}</tr>)}</tbody>
    </table>
  </div>;
}
