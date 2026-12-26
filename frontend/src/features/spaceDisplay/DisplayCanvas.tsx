import "./display.css";
import { t } from "@lingui/core/macro";
import { useEffect, useState } from "react";
import { AnnouncementPanel, CalendarPanel, HereNowPanel, MachinesPanel, TV_ROWS } from "./DisplayPanels";
import { OpeningHoursPanel, PublicStatsPanel } from "./DisplayPanelsMore";
import { InventoryHighlightsPanel, SponsorsPanel } from "./DisplayPanelsExtra";
import { useFittedRows } from "./useFittedRows";
import { availablePanels } from "./useDisplayScreen";
import type { DisplayPanel, DisplayState } from "./api";
import { LiveStatus } from "../../components/ui/LiveStatus";

type Paired = Extract<DisplayState, { state: "paired" }>;

/** Index of the slide on screen. One timeout per slide (not an interval), so each panel keeps its own seconds. */
export function usePlaylist(panels: DisplayPanel[], seconds: Paired["config"]["slide_seconds"], fallback: number, paused = false): number {
  const [index, setIndex] = useState(0);
  const count = panels.length;
  const current = count ? index % count : 0;
  const panel = panels[current];
  useEffect(() => {
    if (count <= 1 || paused) return;
    // The preview draws a draft whose box may be empty (NaN): it then turns at the 5-second floor, never every frame.
    const chosen = seconds[panel] ?? fallback;
    const wait = Math.max(5, Number.isFinite(chosen) ? chosen : 5) * 1000;
    const id = window.setTimeout(() => setIndex((old) => (old + 1) % count), wait);
    return () => window.clearTimeout(id);
  }, [count, current, panel, seconds, fallback, paused]);
  return current;
}

function Slide({ panel, state, now, rows }: { panel: DisplayPanel; state: Paired; now: number; rows: number }) {
  const zone = state.space.timezone || "UTC";
  if (panel === "here_now" && state.here_now) return <HereNowPanel data={state.here_now} rows={rows} />;
  if (panel === "calendar" && state.calendar) return <CalendarPanel data={state.calendar} timeZone={zone} now={now} rows={rows} />;
  if (panel === "machines" && state.machines) return <MachinesPanel data={state.machines} rows={rows} />;
  if (panel === "announcement" && state.announcement) return <AnnouncementPanel text={state.announcement} />;
  if (panel === "public_stats" && state.public_stats) return <PublicStatsPanel data={state.public_stats} />;
  if (panel === "opening_hours" && state.opening_hours) return <OpeningHoursPanel data={state.opening_hours} />;
  if (panel === "inventory_highlights" && state.inventory_highlights) return <InventoryHighlightsPanel data={state.inventory_highlights} />;
  if (panel === "sponsors" && state.sponsors) return <SponsorsPanel data={state.sponsors} />;
  return null;
}

/**
 * The screen's body for its chosen layout: `single` shows the first available panel and stays on it,
 * `grid` shows every panel at once, `playlist` rotates one panel at a time using each panel's seconds.
 * `fit` is the real screen: long lists give up rows until the whole page fits (the settings preview scrolls).
 * Panels only ever fade (CSS opacity, once per slide): no loops, so an Anthias Pi stays cool.
 */
export function DisplayCanvas({ state, now, paused = false, fit = false }: { state: Paired; now: number; paused?: boolean; fit?: boolean }) {
  const panels = availablePanels(state);
  const { layout, slide_seconds: slides, rotation_seconds: fallback } = state.config;
  const index = usePlaylist(layout === "playlist" ? panels : [], slides ?? {}, fallback, paused);
  const shown = layout === "grid" ? panels.join() : panels[layout === "single" ? 0 : index];
  const rows = useFittedRows(layout === "grid" && panels.length > 2 ? 2 : TV_ROWS, `${state.generated_at}/${shown}`, fit);
  if (!panels.length) return <LiveStatus className="text-3xl text-muted">{t`Nothing to show right now.`}</LiveStatus>;
  if (layout === "grid") {
    return <div className="grid gap-10 xl:grid-cols-2">{panels.map((panel) => <div key={panel} className="min-w-0"><Slide panel={panel} state={state} now={now} rows={rows} /></div>)}</div>;
  }
  const panel = layout === "single" ? panels[0] : panels[index];
  return <div key={panel} className="sw-display-fade"><Slide panel={panel} state={state} now={now} rows={rows} /></div>;
}
