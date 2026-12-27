import { ph, plural, t } from "@lingui/core/macro";

/** What members still have open (decision 2405). Counted by the server; see `makerspaces/open_work.py`. */
export type OpenWork = { loans: number; bookings: number; event_places: number; machine_jobs: number; shop_orders: number };
export type WithOpenWork = { open_work?: OpenWork | null };

/** Every module or feature key a sentence below speaks of. */
const NAMED = ["request_workflow", "loans.enabled", "bookings", "events", "machines", "machine_service", "shop"];

/** One sentence per kind still open among the modules or features (`off`) about to be switched off. */
export function openWorkLines(open: OpenWork | null | undefined, off: string[]): string[] {
  // null: the server gives no numbers (the reader is limited to some units, or counting failed).
  if (open === null) return off.some(key => NAMED.includes(key)) ? [t`Something may still be open.`] : [];
  if (!open) return [];
  const going = (...keys: string[]) => keys.some(key => off.includes(key));
  const lines: string[] = [];
  if (open.loans && going("request_workflow", "loans.enabled")) lines.push(plural(ph({ count: open.loans }), {
    one: "# loan is still out. Members keep seeing it, but reminder mails stop while lending is off.",
    other: "# loans are still out. Members keep seeing them, but reminder mails stop while lending is off." }));
  if (open.bookings && going("bookings")) lines.push(plural(ph({ count: open.bookings }), {
    one: "# booking is still open. Members can no longer see it while bookings are off.",
    other: "# bookings are still open. Members can no longer see them while bookings are off." }));
  if (open.event_places && going("events")) lines.push(plural(ph({ count: open.event_places }), {
    one: "# event place is still open. Members can no longer see it while events are off.",
    other: "# event places are still open. Members can no longer see them while events are off." }));
  if (open.machine_jobs && going("machines", "machine_service")) lines.push(plural(ph({ count: open.machine_jobs }), {
    one: "# machine job is still waiting. Members can no longer see it while machines are off.",
    other: "# machine jobs are still waiting. Members can no longer see them while machines are off." }));
  if (open.shop_orders && going("shop")) lines.push(plural(ph({ count: open.shop_orders }), {
    one: "# shop order is not collected. Members can no longer see it while the shop is off.",
    other: "# shop orders are not collected. Members can no longer see them while the shop is off." }));
  return lines;
}
