import { t } from "@lingui/core/macro";
// Job-flow statuses whose backend word would read wrongly to staff (#141). A function, so each call reads the
// active locale; a module-level `t` keeps the locale it was imported in (UX-B P2).
const labels = (): Record<string, string> => ({
  idle: t`Idle`,
  running: t`Running`,
  reserved: t`Reserved`,
  maintenance: t`Maintenance`,
  offline: t`Offline`,
  changes_requested: t`Needs changes`,
  quoted: t`Quote sent`,
  uncollected: t`Not collected`,
});

/** Keep backend status words while following the product’s sentence-case voice. */
export function machineStatusLabel(status: string) {
  const known = labels()[status];
  if (known) return known;
  const words = status.replace(/_/g, " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}
