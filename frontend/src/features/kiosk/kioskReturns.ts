import type { KioskWorkPackage } from "./kioskApi";
import type { LocalCommand } from "./offlineQueueTypes";
import type { KitExpectation } from "../inventory/KitChecklist";

export type ReturnLine = KioskWorkPackage["lines"][number] & { left: number };
export type ReturnCounts = Record<number, string>;

/** Lines with something still out, less what earlier queued returns of the same loaded handover already record. */
export function linesStillOut(work: KioskWorkPackage | undefined, queued: LocalCommand[] = []): ReturnLine[] {
  const counted = new Map<number, number>();
  for (const { envelope, status } of queued) {
    if (status === "failed" || (envelope.kind !== "reviewed_return" && envelope.kind !== "direct_return")) continue;
    for (const row of envelope.payload.resolutions ?? []) {
      counted.set(row.item_id, (counted.get(row.item_id) ?? 0) + (row.returned ?? 0) + (row.damaged ?? 0) + (row.missing ?? 0));
    }
  }
  return (work?.lines ?? []).map(line => ({ ...line, left: line.quantity - line.returned - (counted.get(line.item_id) ?? 0) }))
    .filter(line => line.left > 0);
}

/** How many units the form shows as still out (decision 2434). Not said for a package that was cut short. */
export const shownOutstanding = (work: KioskWorkPackage | undefined, lines: ReturnLine[]) =>
  work && work.lines.length < 100 ? { seen_outstanding: lines.reduce((sum, line) => sum + line.left, 0) } : {};

/** The counted quantities to send, or null until every line has a valid count and something came back.
 *  Individually tracked lines are an all-or-nothing tick, so an untouched one counts as "not returned". */
export function countedReturn(lines: ReturnLine[], counts: ReturnCounts) {
  const rows = lines.map(line => {
    const typed = (counts[line.item_id] ?? "").trim();
    return { item_id: line.item_id, left: line.left, returned: typed === "" ? (line.requires_asset_qr ? 0 : NaN) : Number(typed) };
  });
  if (rows.some(row => !Number.isInteger(row.returned) || row.returned < 0 || row.returned > row.left)) return null;
  const resolutions = rows.filter(row => row.returned > 0).map(({ item_id, returned }) => ({ item_id, returned }));
  if (!resolutions.length) return null;
  return { resolutions, everything: rows.every(row => row.returned === row.left) };
}

/** The kit parts the server expects for this return: a line's parts per returned unit, the box's parts only when
 *  nothing stays out. Null when a part return is counted from a package that does not say which line a part belongs to. */
export function kitForReturn(components: KitExpectation[], counted: ReturnType<typeof countedReturn>): KitExpectation[] | null {
  if (!counted || !components.length) return [];
  if (components.some(row => row.item_id === undefined || row.per_unit === undefined)) return counted.everything ? components : null;
  return components.flatMap(row => {
    if (row.item_id === null) return counted.everything ? [row] : [];
    const returned = counted.resolutions.find(value => value.item_id === row.item_id)?.returned ?? 0;
    return returned ? [{ ...row, quantity: (row.per_unit ?? 1) * returned }] : [];
  });
}

/** Tools tracked one by one each need their own label to be issued: no more and no fewer. */
export const labelsNeededFor = (work: KioskWorkPackage | undefined) =>
  (work?.lines ?? []).reduce((sum, line) => sum + (line.requires_asset_qr ? line.quantity : 0), 0);
