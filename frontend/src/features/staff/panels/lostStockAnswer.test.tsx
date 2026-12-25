/** screens-02a-r5 F1: every stock change is held before it is sent, and only a clear answer to that press releases it. */
import { act, renderHook } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { clearToasts } from "../../../components/ui/toastStore";
import { StructuredApiError } from "../../../lib/api/errors";
import { LostStockAnswer, useLostStockAnswers, type StockCounts } from "./lostStockAnswer";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", () => ({ staffRequest }));

type Item = StockCounts & { id: number };
const first: Item = { id: 27, available_quantity: 9, needs_fix_quantity: 3 };
const all: Item = { ...first, damaged_quantity: 0, lost_quantity: 0 };
const stale = () => new StructuredApiError(409, { code: "stale_count", detail: "Refresh and try again." });
let stock: Item;
beforeEach(() => { clearToasts(); staffRequest.mockReset().mockImplementation(async () => ({ results: [stock] })); });

function deferred() {
  let resolve!: (item: Item) => void; let reject!: (error: unknown) => void;
  const promise = new Promise<Item>((yes, no) => { resolve = yes; reject = no; });
  return { promise, resolve, reject };
}
const hook = () => renderHook(() => useLostStockAnswers<Item>(7)).result.current;
const press = (send: ReturnType<typeof hook>, change: string, seen: Item, delta: Partial<StockCounts>, post: (expected: StockCounts) => Promise<Item>) => {
  const { id, ...counts } = seen;
  return send({ id, name: "Drill", change, seen: counts, delta, post });
};

it.each([
  ["Correction: -1 available", all, { available_quantity: -1 }],
  ["Move 1 to the repair shelf", all, { available_quantity: -1, needs_fix_quantity: 1 }],
  ["Repair 1", first, { available_quantity: 1, needs_fix_quantity: -1 }],
  ["Scrap 1", first, { needs_fix_quantity: -1 }],
] as [string, Item, Partial<StockCounts>][])("never books %s a second time while the first press still runs", async (change, seen, delta) => {
  const send = hook();
  const running = deferred();
  const expected: StockCounts[] = [];
  void press(send, change, seen, delta, counts => { expected.push(counts); return running.promise; });
  stock = { ...seen, available_quantity: seen.available_quantity + (delta.available_quantity ?? 0), needs_fix_quantity: seen.needs_fix_quantity + (delta.needs_fix_quantity ?? 0) };
  // The list was refreshed in between, so the second press has seen the new counts; the first ones are sent all the same.
  const second = await press(send, change, stock, delta, async counts => { expected.push(counts); throw stale(); }).catch(error => error);
  expect(expected[1]).toEqual(expected[0]);
  expect(second).toBeInstanceOf(LostStockAnswer);
  expect(second.message).toMatch(new RegExp(`^Your earlier change to Drill was saved: ${change.replace("+", "\\+")}\\..*This change was not saved: ${change}\\.`));
  expect(second.now).toEqual(stock);
});

it("starts from the new counts once the earlier press was settled, also when its answer comes later", async () => {
  const send = hook();
  const slow = deferred();
  const one = press(send, "Scrap 1", first, { needs_fix_quantity: -1 }, () => slow.promise);
  stock = { ...first, needs_fix_quantity: 2 };
  await press(send, "Scrap 1", first, { needs_fix_quantity: -1 }, async () => { throw stale(); }).catch(() => undefined);
  const third = deferred();
  const sent: StockCounts[] = [];
  const next = press(send, "Scrap 1", stock, { needs_fix_quantity: -1 }, counts => { sent.push(counts); return third.promise; });
  await act(async () => { slow.resolve(stock); await one; });
  // The late answer belongs to the first press: the third one stays held.
  void press(send, "Scrap 1", { ...stock, needs_fix_quantity: 1 }, { needs_fix_quantity: -1 }, counts => { sent.push(counts); return new Promise<Item>(() => {}); });
  expect(sent.map(counts => counts.needs_fix_quantity)).toEqual([2, 2]);
  third.resolve({ ...stock, needs_fix_quantity: 1 });
  expect(await next).toEqual({ item: { ...stock, needs_fix_quantity: 1 } });
});

it("releases a change that was clearly refused", async () => {
  const send = hook();
  const refusal = new StructuredApiError(400, { detail: "Only 2 units can be scrapped." });
  await expect(press(send, "Scrap 3", first, { needs_fix_quantity: -3 }, async () => { throw refusal; })).rejects.toBe(refusal);
  const sent: StockCounts[] = [];
  const now = { ...first, needs_fix_quantity: 2 };
  await press(send, "Scrap 1", now, { needs_fix_quantity: -1 }, async counts => { sent.push(counts); return now; });
  expect(sent[0].needs_fix_quantity).toBe(2);
});

it("still holds a change after the screen was left, and drops it with the session (screens-02a-r6 F1)", async () => {
  const expected: StockCounts[] = [];
  const slow = deferred();
  const left = press(hook(), "Scrap 1", first, { needs_fix_quantity: -1 }, counts => { expected.push(counts); return slow.promise; }).catch(error => error);
  stock = { ...first, needs_fix_quantity: 2 };
  void press(hook(), "Scrap 1", stock, { needs_fix_quantity: -1 }, counts => { expected.push(counts); return new Promise<Item>(() => {}); });
  expect(expected[1]).toEqual(expected[0]);
  clearToasts();
  void press(hook(), "Scrap 1", stock, { needs_fix_quantity: -1 }, counts => { expected.push(counts); return new Promise<Item>(() => {}); });
  expect(expected[2].needs_fix_quantity).toBe(2);
  // An answer of the person who left asks the server for nothing and holds nothing for the next one.
  slow.reject(new TypeError("Failed to fetch"));
  expect(await left).toBeInstanceOf(TypeError);
  expect(staffRequest).not.toHaveBeenCalled();
});
