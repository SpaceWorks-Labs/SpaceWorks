import { ph, plural, t } from "@lingui/core/macro";
import { useEffect, useState, useSyncExternalStore } from "react";
import { useQuery } from "@tanstack/react-query";
import { useFittedRows } from "../spaceDisplay/useFittedRows";
import { KioskLayout } from "../../components/layouts";
import { Card } from "../../components/ui";
import { StructuredApiError } from "../../lib/api";
import { presenceApi, presenceKeys, type PresenceTVRow } from "./api";
import { clockTime, presenceStatusLabels } from "./presenceCopy";
import { isRetryable } from "../../lib/api/errors";

/** The server caches the projection for at most 30 s, so polling faster buys nothing. */
export const TV_REFRESH_MS = 30_000;

/** A wall screen cannot be scrolled, so the rest are counted instead (screens-09 F5). The totals count everyone.
 *  A small or portrait screen holds fewer: rows are given up until the page fits (screens-09-r2 F9). */
const MAX_ON_SCREEN = 12;

function useOnline() {
  const [online, setOnline] = useState(() => typeof navigator === "undefined" || navigator.onLine !== false);
  useEffect(() => {
    const update = () => setOnline(navigator.onLine !== false);
    window.addEventListener("online", update);
    window.addEventListener("offline", update);
    return () => { window.removeEventListener("online", update); window.removeEventListener("offline", update); };
  }, []);
  return online;
}

const onResize = (changed: () => void) => { window.addEventListener("resize", changed); return () => window.removeEventListener("resize", changed); };

export type PresenceNowBoardProps = { slug: string; spaceName: string;
  /** false (module off or bootstrap says so) renders the unavailable state and sends no request. */
  enabled: boolean };

/** The public "who's in now" display. Rows carry only what the privacy rules let through:
 * a name or "A member"/"A guest", a status, an optional public project/event title and a time. */
export function PresenceNowBoard({ slug, spaceName, enabled }: PresenceNowBoardProps) {
  const online = useOnline();
  // refetchIntervalInBackground stays false: a hidden tab (screen off, other tab) stops polling.
  const tv = useQuery({ queryKey: presenceKeys.tv(slug), queryFn: () => presenceApi.tv(slug), enabled: enabled && Boolean(slug),
    refetchInterval: TV_REFRESH_MS, refetchIntervalInBackground: false,
    retry: (count, error) => count < 1 && !(error instanceof StructuredApiError && error.status === 404) });
  const missing = !enabled || (tv.error instanceof StructuredApiError && tv.error.status === 404);
  const rows = tv.data ?? [];
  // A phone held upright scrolls; anything wider, such as a small screen mounted upright (720 px), may be on a wall.
  const onWall = useSyncExternalStore(onResize, () => window.innerWidth >= 600);
  const shown = useFittedRows(Math.min(rows.length, MAX_ON_SCREEN) || 1, String(tv.dataUpdatedAt), onWall);
  const hidden = rows.length - shown;
  const canFullscreen = typeof document !== "undefined" && typeof document.documentElement.requestFullscreen === "function";
  const state = missing ? { status: "ready" as const } : tv.isLoading ? { status: "loading" as const }
    : tv.isError && !tv.data ? { status: "error" as const, error: isRetryable(tv.error) ? (t`Couldn't load who's in. Retrying automatically.`) : (tv.error instanceof Error ? tv.error.message : t`This content is no longer available for your access.`), onRetry: isRetryable(tv.error) ? () => void tv.refetch() : undefined } : { status: "ready" as const };
  return <KioskLayout mode="work" state={state}
    isEmpty={missing || (tv.isSuccess && rows.length === 0)}
    empty={{ message: missing ? t`This display isn't available for this makerspace.` : t`No one is checked in right now.` }}
    context={{ title: t`Who's in at ${spaceName}`, subtitle: tv.dataUpdatedAt ? t`Updated ${ph({ clockTime: clockTime(new Date(tv.dataUpdatedAt).toISOString()) })}` : t`Live presence` }}
    connection={{ online: online && !(tv.isError && tv.data) }}
    headerActions={canFullscreen ? [{ label: t`Full screen`, onClick: () => void document.documentElement.requestFullscreen().catch(() => undefined) }] : []}
    work={{ capture: <><ul aria-label={t`People here now`} className="grid gap-3 xl:grid-cols-2">{rows.slice(0, shown).map((row, index) => <PresenceTVItem key={`${row.since}-${index}`} row={row} />)}</ul>
      {hidden > 0 ? <p className="mt-4 text-2xl font-semibold text-ink">{plural(ph({ hidden }), { one: "and # more here now", other: "and # more here now" })}</p> : null}</>,
      panel: <Card className="grid gap-4">
        <p className="text-sm text-muted">{t`Here now`}</p>
        <p className="font-accent text-heading text-brand-ink tabular-nums" aria-live="polite">{rows.length}</p>
        <ul className="grid gap-1 text-base">{(["working", "attending_event", "visiting", "guest"] as const).map((status) => {
          const count = rows.filter((row) => row.status === status).length;
          return count ? <li key={status} className="flex justify-between gap-3"><span>{presenceStatusLabels()[status]}</span><span className="tabular-nums">{count}</span></li> : null;
        })}</ul>
      </Card> }} />;
}

function PresenceTVItem({ row }: { row: PresenceTVRow }) {
  const detail = row.status === "working" ? row.project_title : row.status === "attending_event" ? row.event_title : undefined;
  return <li className="grid min-w-0 gap-1 rounded-xl border border-line bg-panel p-5">
    <p className="break-words text-2xl font-semibold text-ink">{row.display_name}</p>
    <p className="break-words text-lg text-muted">{presenceStatusLabels()[row.status] ?? t`Status unavailable`}{detail ? <> · <span className="text-ink">{detail}</span></> : null}</p>
    <p className="text-base text-muted">{t`Here since `}<time className="tabular-nums" dateTime={row.since}>{clockTime(row.since)}</time></p>
  </li>;
}
