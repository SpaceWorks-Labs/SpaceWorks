/** stock-once: one key per change until the server clearly accepted a change at that place. */
import { beforeEach, expect, it } from "vitest";
import { clearToasts } from "../../../components/ui/toastStore";
import { AlreadySavedError, NetworkError, StructuredApiError } from "../../../lib/api/errors";
import { sendOnce } from "./useOperationId";

const keys: string[] = [];
const ok = async (key: string) => { keys.push(key); };
const lost = async (key: string) => { keys.push(key); throw new NetworkError(); };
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

it("r2 F1: a repeat is not a success: it says so, and the next press is a new change", async () => {
  const repeat = async (key: string) => { keys.push(key); throw new AlreadySavedError("2026-12-21T09:30:00Z"); };
  await sendOnce("row:1", 8, lost).catch(() => undefined);
  await expect(sendOnce("row:1", 8, repeat)).rejects.toThrow(/^This change was already saved on .*2026.*Nothing was booked now\. If this is a new change, press again\.$/);
  await sendOnce("row:1", 8, ok);
  expect(keys[1]).toBe(keys[0]);
  expect(keys[2]).not.toBe(keys[0]);
});

it("r2 F2: only a lost answer or a 5xx may be saved; a refusal keeps its own words", async () => {
  const fail = (error: Error) => sendOnce("row:1", 8, async key => { keys.push(key); throw error; });
  await expect(fail(new NetworkError())).rejects.toThrow(/^Your change may already be saved/);
  await expect(fail(new StructuredApiError(500, { detail: "Broken." }))).rejects.toThrow(/^Broken\. Your change may already be saved/);
  const refusal = new StructuredApiError(409, { detail: "Out of stock." });
  await expect(fail(refusal)).rejects.toBe(refusal);
  expect(new Set(keys).size).toBe(1); // the refusal says nothing about the lost sends before it
});

it("r2 F3: a success does not lose the key of a second send whose answer is lost", async () => {
  let fail!: (error: Error) => void;
  const second = new Promise<void>((_yes, no) => { fail = no; });
  const slow = hanging("");
  const first = sendOnce("row:1", 8, key => { keys.push(key); return slow.answer; });
  const again = sendOnce("row:1", 8, key => { keys.push(key); return second; }).catch(() => undefined);
  slow.resolve(); await first;
  fail(new NetworkError()); await again;
  await sendOnce("row:1", 8, ok);
  expect(new Set(keys.filter(Boolean)).size).toBe(1);
});

it("money-once O1: the same change sent again during its upload waits for it: one key, one body", async () => {
  let finish!: (body: number) => void;
  let uploads = 0;
  const prepare = () => { uploads += 1; return new Promise<number>(done => { finish = done; }); };
  const sent: [string, number][] = [];
  const send = async (key: string, body: number) => { sent.push([key, body]); };
  const first = sendOnce("row:1", 8, send, prepare);
  const again = sendOnce("row:1", 8, send, prepare);
  finish(1);
  await Promise.all([first, again]);
  expect(uploads).toBe(1);
  expect(sent).toHaveLength(2);
  expect(sent[1]).toEqual(sent[0]);
});

it("money-once O1: a failed upload is made again, and its key is not left behind", async () => {
  await expect(sendOnce("row:1", 8, ok, async () => { throw new Error("No upload."); })).rejects.toThrow("No upload.");
  const bodies: number[] = [];
  await sendOnce("row:1", 8, async (_key, body) => { bodies.push(body); }, async () => 2);
  expect(bodies).toEqual([2]);
});

it("money-once O2: after a lost answer a refusal keeps the body with its key", async () => {
  let made = 0;
  const sent: [string, number][] = [];
  const prepare = async () => ++made;
  const answers = [new NetworkError(), new StructuredApiError(429, { detail: "Too many." }), null];
  const press = () => sendOnce("row:1", 8, async (key: string, body: number) => {
    sent.push([key, body]);
    const answer = answers.shift();
    if (answer) throw answer;
  }, prepare).catch(() => undefined);
  await press(); await press(); await press();
  expect(made).toBe(1);
  expect(sent[1]).toEqual(sent[0]);
  expect(sent[2]).toEqual(sent[0]);
});

it("prepares what is sent once for a lost change, and sends nothing when that fails", async () => {
  let made = 0;
  const bodies: number[] = [];
  const prepare = async () => ++made;
  await expect(sendOnce("row:1", 8, ok, async () => { throw new Error("No upload."); })).rejects.toThrow("No upload.");
  expect(keys).toHaveLength(0);
  await sendOnce("row:1", 8, async (key, body) => { bodies.push(body); await lost(key); }, prepare).catch(() => undefined);
  await sendOnce("row:1", 8, async (_key, body) => { bodies.push(body); }, prepare);
  expect(bodies).toEqual([1, 1]);
});
