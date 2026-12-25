/** stock-once: one key per change until the server clearly accepted a change at that place. */
import { beforeEach, expect, it } from "vitest";
import { clearToasts } from "../../../components/ui/toastStore";
import { sendOnce } from "./useOperationId";

const keys: string[] = [];
const ok = async (key: string) => { keys.push(key); };
const lost = async (key: string) => { keys.push(key); throw new TypeError("Failed to fetch"); };
const hanging = (key: string) => {
  let resolve!: () => void;
  const answer = new Promise<void>(yes => { resolve = yes; });
  keys.push(key);
  return { answer, resolve };
};
beforeEach(() => { keys.length = 0; clearToasts(); });

it("keeps the key after a lost answer and starts a new one after a clear success", async () => {
  await sendOnce("row:1", 8, lost).catch(() => undefined);
  await sendOnce("row:1", 8, ok);
  await sendOnce("row:1", 8, ok);
  expect(keys[1]).toBe(keys[0]);
  expect(keys[2]).not.toBe(keys[0]);
});

it("keeps the key of the first amount while another amount is refused, and never shares it between rows", async () => {
  await sendOnce("row:1", 8, lost).catch(() => undefined);
  await sendOnce("row:1", 9, lost).catch(() => undefined);
  await sendOnce("row:2", 8, ok);
  await sendOnce("row:1", 8, ok);
  expect(keys[3]).toBe(keys[0]);
  expect(new Set(keys).size).toBe(3);
});

it("a late success does not free a change that was sent after it, nor one that still runs", async () => {
  const slow = { first: undefined as undefined | ReturnType<typeof hanging>, other: undefined as undefined | ReturnType<typeof hanging> };
  const first = sendOnce("row:1", 1, key => (slow.first = hanging(key)).answer);
  const other = sendOnce("row:1", 2, key => (slow.other = hanging(key)).answer);
  await sendOnce("row:1", 3, lost).catch(() => undefined);
  slow.other!.resolve(); await other;
  await sendOnce("row:1", 3, lost).catch(() => undefined);
  await sendOnce("row:1", 1, lost).catch(() => undefined);
  expect(keys[3]).toBe(keys[2]);
  expect(keys[4]).toBe(keys[0]);
  slow.first!.resolve(); await first;
});

it("gives the next person on a shared desk a new key", async () => {
  await sendOnce("row:1", 8, lost).catch(() => undefined);
  clearToasts();
  await sendOnce("row:1", 8, ok);
  expect(keys[1]).not.toBe(keys[0]);
});
