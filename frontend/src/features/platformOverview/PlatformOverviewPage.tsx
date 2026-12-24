import { formatDate, formatDateTime } from "../../lib/format";
import { t } from "@lingui/core/macro";
import { useMemo, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { DashboardLayout } from "../../components/layouts";
import { refreshFailedCallout } from "../../components/layouts/refreshFailure";
import type { Stat } from "../../components/ui";
import { eventErrorText } from "../staff/eventUi";
import { OverviewBlockSection } from "./OverviewBlockSection";
import { OverviewModulesSection } from "./OverviewModulesSection";
import { OverviewMoneySection } from "./OverviewMoneySection";
import { PlatformOverviewControls } from "./PlatformOverviewControls";
import { formatValue } from "./overviewFormat";
import {
  isComputing, overviewReady, readyOverview, refreshOverview, usePlatformOverview,
  type OverviewQuery, type PlatformOverview,
} from "./platformOverviewApi";
import { isRetryable } from "../../lib/api/errors";

const HEADLINE = (): [block: string, metric: string, label: string][] => [
  ["people", "members", t`Active members`], ["lending", "loans_out", t`Loans out now`],
  ["events", "events_held", t`Events held`], ["machines", "session_hours", t`Machine hours`],
];

function headline(data: PlatformOverview): Stat[] {
  const stats: Stat[] = [{ label: t`Spaces counted`, value: data.spaces.length }];
  for (const [blockKey, metricKey, label] of HEADLINE()) {
    const block = data.blocks.find(item => item.key === blockKey);
    const metric = block?.metrics.find(item => item.key === metricKey);
    if (block && metric) stats.push({ label, value: formatValue(metric.unit, block.totals[metricKey]) });
  }
  return stats;
}

/** UX-D: the window is counted in UTC days, so it is drawn in UTC too (local dates showed a day early west of UTC). */
function windowText(data: PlatformOverview) {
  const utc: Intl.DateTimeFormatOptions = { dateStyle: "medium", timeZone: "UTC" };
  const end = formatDate(data.window.ends_at, utc);
  const computed = formatDateTime(data.computed_at);
  if (!data.window.starts_at) return t`From the beginning to ${end} (UTC days). Computed ${computed}.`;
  const start = formatDate(data.window.starts_at, utc);
  return t`From ${start} to ${end} (UTC days). Computed ${computed}.`;
}

/**
 * Superadmin platform overview (#183A): every live space's totals combined, with the per-space
 * breakdown beside each total. Counts and money only; money stays per currency.
 */
export function PlatformOverviewPage() {
  const [query, setQuery] = useState<OverviewQuery>({ preset: "this_month", start: "", end: "", includeExcluded: false });
  const [refreshing, setRefreshing] = useState(false);
  const [refreshError, setRefreshError] = useState<unknown>(null);
  const client = useQueryClient();
  const result = usePlatformOverview(query);
  const response = result.data;
  const data = readyOverview(response);
  const spaces = useMemo(() => {
    const reportsSpaceIds = new Set(data?.reports_space_ids);
    return new Map((data?.spaces ?? []).map(space => [space.id, { ...space, reportsEnabled: reportsSpaceIds.has(space.id) }]));
  }, [data]);
  const refresh = async () => {
    setRefreshing(true);
    setRefreshError(null);
    // UX-D: a failed recompute used to vanish as an unhandled rejection; it is shown, with Retry when one can help.
    try { await refreshOverview(query); } catch (error) { setRefreshError(error); } finally {
      setRefreshing(false);
      void client.invalidateQueries({ queryKey: ["platform-overview"] });
    }
  };
  const computing = isComputing(response) || result.isPlaceholderData;
  const main = data ? [
    ...data.blocks.map(block => ({ title: block.label, empty: { message: t`No spaces in this view.` }, isEmpty: !block.rows.length,
      content: <OverviewBlockSection block={block} spaces={spaces} /> })),
    ...(data.money ? [{ title: t`Money`, empty: { message: t`Money is off in every space.` },
      content: <OverviewMoneySection money={data.money} spaces={spaces} /> }] : []),
    { title: t`Modules`, empty: { message: t`No modules ship in this deployment.` }, isEmpty: !data.modules.length,
      content: <OverviewModulesSection data={data} spaces={spaces} /> },
  ] : [];
  return <DashboardLayout width="wide"
    header={{ eyebrow: t`Platform`, title: t`Platform overview`,
      subtitle: t`Every space's totals combined, with each space's own numbers beside them. Counts and money only; no member names.` }}
    state={{ status: result.isLoading ? "loading" : "ready", notice: data && !result.isPlaceholderData ? refreshFailedCallout(result) : undefined }}
    progress={<div className="grid gap-3">
      <PlatformOverviewControls query={query} onChange={setQuery} ready={Boolean(data) && !computing}
        excludedCount={data ? data.excluded_count : null} onRefresh={() => void refresh()} refreshing={refreshing} />
      {result.error && !data ? <div role="alert" className="flex flex-wrap items-center gap-3 text-sm text-ink">
        <span>{eventErrorText(result.error)}</span>
        {isRetryable(result.error) ? <button type="button" className="desk-button min-h-11" onClick={() => { void result.refetch(); }}>{t`Try again`}</button> : null}
      </div> : null}
      {refreshError ? <div role="alert" className="flex flex-wrap items-center gap-3 text-sm text-danger">
        <span>{t`Couldn't recompute the totals.`} {eventErrorText(refreshError)}</span>
        {isRetryable(refreshError) ? <button type="button" className="desk-button min-h-11" onClick={() => void refresh()}>{t`Try again`}</button> : null}
      </div> : null}
      <p role="status" className="text-sm text-muted">
        {!overviewReady(query) ? t`Choose a start and an end date to see a custom period.`
          : computing ? t`Working out the totals. Large platforms can take a minute; this page updates by itself.`
            : data ? windowText(data) : ""}
      </p>
      {result.isPlaceholderData && data ? <p className="text-sm text-muted">{t`Until then the figures below are still for the earlier choice.`} {windowText(data)}</p> : null}
    </div>}
    stats={data ? headline(data) : []}
    main={main} />;
}
