import { ph, t } from "@lingui/core/macro";
import { toastSession } from "../../../components/ui/toastStore";
import { staffRequest } from "../../../lib/api";
import { StructuredApiError } from "../../../lib/api/errors";
import { definiteRefusal } from "./linkedConsumableApi";

/** The counts a stock write is checked against; the repair shelf knows only the first two. */
export type StockCounts = { available_quantity: number; needs_fix_quantity: number; damaged_quantity?: number; lost_quantity?: number };
/** What a change was, in the words of the button ("Scrap 2"), and the counts it leaves behind. `running`: no answer yet. */
type Sent = { change: string; after: StockCounts; running: boolean };
type Held = { before: StockCounts; sent: Sent[] };

/** The server refuses a stock write whose counts are no longer the ones the person was looking at. */
export const isStaleCount = (error: unknown) => error instanceof StructuredApiError && error.status === 409 && error.code === "stale_count";
/** Every 409 on a stock write is a refusal: nothing was saved. No answer, or a 5xx, may have been saved. */
const refused = (error: unknown) => definiteRefusal(error) || (error instanceof StructuredApiError && error.status === 409);
const same = (a: StockCounts, b: StockCounts) => (Object.keys(a) as (keyof StockCounts)[]).every(key => a[key] === b[key]);

function countsText(counts: StockCounts) {
  const shelf = t`${ph({ available: counts.available_quantity })} available, ${ph({ needsFix: counts.needs_fix_quantity })} to fix`;
  return counts.damaged_quantity === undefined ? shelf
    : `${shelf}, ${t`${ph({ damaged: counts.damaged_quantity })} damaged, ${ph({ lost: counts.lost_quantity ?? 0 })} lost`}`;
}

/** The server's answer to a stock write never came. `now` is set when the change may be saved and the amount must be typed again. */
export class LostStockAnswer<Item> extends Error {
  constructor(message: string, readonly now: Item | null = null) { super(message); }
}

const pick = (from: StockCounts, like: StockCounts) => Object.fromEntries((Object.keys(like) as (keyof StockCounts)[]).map(key => [key, from[key]])) as StockCounts;

/**
 * Kept outside the screen, so a change is still held after Back and coming back (screens-02a-r6 F1). The key starts with
 * the session: its number changes when somebody signs out and is never used again, so the next person meets nothing here.
 */
const heldChanges = new Map<string, Held>();

/**
 * Sends a stock write so that it is never booked twice (screens-02a-r3 F1). A change is held BEFORE it is sent and dropped
 * only by a clear answer to that very press (screens-02a-r5 F1). While one is held, every press for that item sends the
 * counts of the first press, so the server accepts at most one of them. New counts are used only after the person has seen
 * them, and then the amount has to be typed again.
 */
export function useLostStockAnswers<Item extends StockCounts & { id: number }>(makerspaceId: number) {
  const load = (id: number) => staffRequest<{ results: Item[] }>(`/admin/makerspace/${makerspaceId}/inventory?id=${id}&archived=all`)
    .then(page => page.results.find(item => item.id === id) ?? null).catch(() => null);

  /** `saved` says so when the answer was lost but the stock shows this very change; it is empty after an ordinary answer. */
  async function send({ id, name, change, seen, delta, post }: { id: number; name: string; change: string; seen: StockCounts;
    delta: Partial<StockCounts>; post: (expected: StockCounts) => Promise<Item> }): Promise<{ item: Item; saved?: string }> {
    const session = toastSession();
    // The repair shelf checks two counts and the inventory screen four, so each keeps its own first counts.
    const place = [session, makerspaceId, id, Object.keys(seen).length].join(":");
    const entry = heldChanges.get(place) ?? { before: seen, sent: [] };
    const { before } = entry;
    const after = Object.fromEntries((Object.keys(before) as (keyof StockCounts)[])
      .map(key => [key, (before[key] ?? 0) + (delta[key] ?? 0)])) as StockCounts;
    const mine: Sent = { change, after, running: true };
    entry.sent.push(mine);
    heldChanges.set(place, entry);
    // Another press may have settled this entry, or begun a new one, while this press waited: touch only this one.
    const settle = () => { if (heldChanges.get(place) === entry) heldChanges.delete(place); };
    try {
      const item = await post(before);
      settle();
      return { item };
    } catch (error) {
      const earlier = entry.sent.slice(0, entry.sent.indexOf(mine));
      const wasRefused = refused(error);
      mine.running = false;
      if (wasRefused) {
        entry.sent.splice(earlier.length, 1);
        if (!entry.sent.length) settle();
        if (!earlier.length || !isStaleCount(error)) throw error;
      } else if (!heldChanges.has(place)) heldChanges.set(place, entry);
      if (session !== toastSession()) throw error;
      const now = await load(id);
      if (!now) throw new LostStockAnswer<Item>(t`The answer for ${ph({ name })} was lost, so your change may already be saved. Press again when you are connected: it will not be booked twice.`);
      const [was, is] = [countsText(before), countsText(pick(now, before))];
      const booked = [...earlier, ...(wasRefused ? [] : [mine])].find(row => same(row.after, now));
      if (!booked && same(before, now)) throw new LostStockAnswer<Item>(t`The answer for ${ph({ name })} was lost and the stock has not changed. Press again: it will not be booked twice.`);
      settle();
      if (!booked) throw new LostStockAnswer<Item>(t`The answer for ${ph({ name })} was lost. Before: ${ph({ before: was })}. Now: ${ph({ countsNow: is })}. Your change may already be saved, so check before you enter it again.`, now);
      // Pressing the same change again after a lost answer is a retry. While the first press still runs it may be a second change.
      if (same(booked.after, after) && !booked.running) return { item: now, saved: t`The answer for ${ph({ name })} was lost, but the stock shows that this change was saved: ${ph({ change })}. Before: ${ph({ before: was })}. Now: ${ph({ countsNow: is })}.` };
      // screens-02a-r4 F2: the change that was saved is the earlier one; the one just pressed is not booked.
      throw new LostStockAnswer<Item>(t`Your earlier change to ${ph({ name })} was saved: ${ph({ earlier: booked.change })}. Before: ${ph({ before: was })}. Now: ${ph({ countsNow: is })}. This change was not saved: ${ph({ change })}. Enter it again if it is still needed.`, now);
    }
  }
  return send;
}
