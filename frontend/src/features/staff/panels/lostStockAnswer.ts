import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { staffRequest } from "../../../lib/api";
import { StructuredApiError } from "../../../lib/api/errors";
import { definiteRefusal } from "./linkedConsumableApi";

/** The counts a stock write is checked against; the repair shelf knows only the first two. */
export type StockCounts = { available_quantity: number; needs_fix_quantity: number; damaged_quantity?: number; lost_quantity?: number };
/** What a change was, in the words of the button ("Scrap 2"), and the counts it leaves behind. */
type Sent = { change: string; after: StockCounts };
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
 * Sends a stock write so that a lost answer never books it twice (screens-02a-r3 F1). While an answer is missing, every
 * press for that item sends the counts of the first press, so the server accepts at most one of them. New counts are used
 * only after the person has seen them, and then the amount has to be typed again.
 */
export function useLostStockAnswers<Item extends StockCounts & { id: number }>(makerspaceId: number) {
  const [held] = useState(() => new Map<number, Held>());
  const load = (id: number) => staffRequest<{ results: Item[] }>(`/admin/makerspace/${makerspaceId}/inventory?id=${id}&archived=all`)
    .then(page => page.results.find(item => item.id === id) ?? null).catch(() => null);

  /** `saved` says so when the answer was lost but the stock shows this very change; it is empty after an ordinary answer. */
  async function send({ id, name, change, seen, delta, post }: { id: number; name: string; change: string; seen: StockCounts;
    delta: Partial<StockCounts>; post: (expected: StockCounts) => Promise<Item> }): Promise<{ item: Item; saved?: string }> {
    const earlier = held.get(id);
    const before = earlier?.before ?? seen;
    const after = Object.fromEntries((Object.keys(before) as (keyof StockCounts)[])
      .map(key => [key, (before[key] ?? 0) + (delta[key] ?? 0)])) as StockCounts;
    try {
      const item = await post(before);
      held.delete(id);
      return { item };
    } catch (error) {
      if (refused(error) && !(earlier && isStaleCount(error))) throw error;
      const sent = refused(error) ? earlier!.sent : [...(earlier?.sent ?? []), { change, after }];
      held.set(id, { before, sent });
      const now = await load(id);
      if (!now) throw new LostStockAnswer<Item>(t`The answer for ${ph({ name })} was lost, so your change may already be saved. Press again when you are connected: it will not be booked twice.`);
      const [was, is] = [countsText(before), countsText(pick(now, before))];
      const booked = sent.find(row => same(row.after, now));
      if (!booked && same(before, now)) throw new LostStockAnswer<Item>(t`The answer for ${ph({ name })} was lost and the stock has not changed. Press again: it will not be booked twice.`);
      held.delete(id);
      if (!booked) throw new LostStockAnswer<Item>(t`The answer for ${ph({ name })} was lost. Before: ${ph({ before: was })}. Now: ${ph({ now: is })}. Your change may already be saved, so check before you enter it again.`, now);
      if (same(booked.after, after)) return { item: now, saved: t`The answer for ${ph({ name })} was lost, but the stock shows that this change was saved: ${ph({ change })}. Before: ${ph({ before: was })}. Now: ${ph({ now: is })}.` };
      // screens-02a-r4 F2: the change that was saved is the earlier one; the one just pressed is not booked.
      throw new LostStockAnswer<Item>(t`Your earlier change to ${ph({ name })} was saved: ${ph({ earlier: booked.change })}. Before: ${ph({ before: was })}. Now: ${ph({ now: is })}. This change was not saved: ${ph({ change })}. Enter it again if it is still needed.`, now);
    }
  }
  return send;
}
