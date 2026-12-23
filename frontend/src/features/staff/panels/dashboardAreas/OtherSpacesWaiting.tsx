import { ph, plural, t } from "@lingui/core/macro";
import { useQueries } from "@tanstack/react-query";
import { RouteLink } from "../../../../components/ui/RouteLink";
import { staffRequest } from "../../../../lib/api";
import { isRetryable } from "../../../../lib/api/errors";
import { consoleSessionHref } from "../../../../lib/api/sessionContext";
import { staffTabPath } from "../../staffTabs";
import { isActionable, isUrgent, itemLabel, type Attention } from "./attention";
import { LiveStatus } from "../../../../components/ui/LiveStatus";

const FOCUS = "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus";
/** Each space is one small counts-only read; past this many the space switcher is the better tool. */
export const OTHER_SPACES_SHOWN = 6;

export type OtherSpace = { id: number; name: string; slug: string };

export const attentionKey = (makerspaceId: number) => ["dashboard-attention", makerspaceId] as const;

/**
 * DEEP-UX-6: a person who runs several spaces had to open each one to learn whether anything was waiting
 * there. This lists the OTHER spaces they staff with what is waiting on them in each, built from the same
 * per-space "Waiting on me" route (`operations-attention`), so every count is already narrowed to that
 * person's actions, modules and rbac scope in that space. Nothing is aggregated server-side, and a space
 * that fails to load says so with a retry instead of reading as zero.
 */
export function OtherSpacesWaiting({ spaces }: { spaces: readonly OtherSpace[] }) {
  const shown = spaces.slice(0, OTHER_SPACES_SHOWN);
  const reads = useQueries({ queries: shown.map(space => ({
    queryKey: attentionKey(space.id), staleTime: 60_000, retry: false,
    queryFn: ({ signal }: { signal: AbortSignal }) => staffRequest<Attention>(`/admin/makerspace/${space.id}/dashboard/attention`, { signal }),
  })) });
  if (!shown.length) return null;
  return <section aria-labelledby="other-spaces-waiting" className="grid gap-3">
    <h2 id="other-spaces-waiting" className="title-panel">{t`Your other spaces`}</h2>
    <ul className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">{shown.map((space, index) => {
      const read = reads[index];
      const href = consoleSessionHref(staffTabPath("dashboard", false, space.slug));
      const waiting = (read.data?.waiting ?? []).filter(item => isActionable(item.key));
      const total = waiting.reduce((sum, item) => sum + item.count, 0);
      const urgent = waiting.filter(item => isUrgent(item.key)).reduce((sum, item) => sum + item.count, 0);
      const top = waiting[0];
      const largest = top ? itemLabel(top.key) : "";
      return <li key={space.id} className="grid gap-2 rounded-xl border border-line bg-panel px-4 py-3">
        <RouteLink href={href} className={`flex min-h-11 items-center justify-between gap-3 rounded-control hover:bg-hover ${FOCUS}`}>
          <span className="min-w-0 text-sm font-semibold text-ink [overflow-wrap:anywhere]">{space.name}</span>
          {/* Explicit spaces keep the link's accessible name "Forge 3 items waiting", not "Forge3items waiting". */}
          {read.isSuccess ? <>{" "}<span className={`shrink-0 text-sm font-semibold tabular-nums ${total ? "rounded-full bg-emphasis px-2.5 py-0.5 text-on-emphasis" : "text-muted"}`}>
            {total}{" "}<span className="sr-only">{plural(total, { one: "item waiting", other: "items waiting" })}</span></span></> : null}
        </RouteLink>
        {read.isLoading ? <LiveStatus className="text-xs text-muted">{t`Checking what is waiting…`}</LiveStatus> : null}
        {read.isError ? <div role="alert" className="flex flex-wrap items-center gap-2 text-xs">
          <span className="min-w-0 flex-1">{t`Couldn't load this space. Its numbers are missing, not zero.`}</span>
          {isRetryable(read.error) ? <button type="button" className={`desk-button min-h-11 ${FOCUS}`} onClick={() => { void read.refetch(); }}>{t`Try again`}</button> : null}
        </div> : null}
        {read.isSuccess ? <p className="text-xs text-muted">{!total ? t`Nothing waiting on you.`
          : urgent ? plural(urgent, { one: `# urgent. Largest: ${largest}.`, other: `# urgent. Largest: ${largest}.` })
          : top ? t`Largest: ${largest} (${ph({ topCount: top.count })}).` : ""}</p> : null}
      </li>;
    })}</ul>
    {spaces.length > shown.length ? <p className="text-sm text-muted">{t`Showing ${ph({ shownCount: shown.length })} of ${ph({ spacesCount: spaces.length })} spaces. Use the space switcher for the rest.`}</p> : null}
  </section>;
}
