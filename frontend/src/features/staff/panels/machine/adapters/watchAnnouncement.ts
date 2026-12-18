import { t } from "@lingui/core/macro";

/** The visible "m:ss" left on a camera watch. It ticks every second, so it must never sit in a live region. */
export function watchClock(remaining: number) {
  return `${Math.floor(remaining / 60)}:${String(remaining % 60).padStart(2, "0")}`;
}

/** UX-1.7: what a watch's always-mounted status region says. The text changes only at the three
 *  moments worth hearing (started, one minute left, closed), so it is announced once each time
 *  instead of every second. `active` is false when there is no watch or it was stopped by hand. */
export function watchAnnouncement(active: boolean, remaining: number) {
  if (!active) return "";
  if (remaining <= 0) return t`The watch has closed.`;
  if (remaining <= 60) return t`One minute left in this watch.`;
  return t`Watch started. It closes on its own after five minutes.`;
}
