import { ph, t } from "@lingui/core/macro";
import type { HoursSummary } from "./openingHours";

/** Today's hours as a disclosure over the weekly table; shared by the header and the contact block (persona-fx-public F11). */
export function OpeningHoursDetails({ hours }: { hours: HoursSummary }) {
  return <details>
    <summary className="cursor-pointer rounded-control font-semibold text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus">{hours.today}</summary>
    <table className="mt-2 text-sm"><caption className="sr-only">{t`Weekly opening hours`}</caption><tbody>
      {hours.week.map((row) => <tr key={row.day} className={row.isToday ? "font-semibold text-ink" : "text-muted"}>
        <th scope="row" className="py-0.5 pr-4 text-left font-[inherit]">{row.day}</th><td className="tabular-nums">{row.special ? t`${ph({ hours: row.hours })} (today only)` : row.hours}</td>
      </tr>)}
    </tbody></table>
    {hours.upcoming.length ? <table className="mt-2 text-sm"><caption className="text-left font-semibold text-ink">{t`Changed hours in the next two weeks`}</caption><tbody>
      {hours.upcoming.map((row) => <tr key={row.day} className="text-muted">
        <th scope="row" className="py-0.5 pr-4 text-left font-[inherit]">{row.day}</th><td className="tabular-nums">{row.hours}</td>
      </tr>)}
    </tbody></table> : null}
  </details>;
}
