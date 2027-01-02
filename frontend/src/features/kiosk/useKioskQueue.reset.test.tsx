import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { installMemoryIndexedDb } from "../../test/memoryIndexedDb";
import { enqueueCommand, listQueues, loadQueue, saveWorkPackage } from "./offlineQueueStore";
import { draft, lease, session, work } from "./offlineTestFixtures";
import { useKioskQueue } from "./useKioskQueue";

vi.mock("./kioskReplayClient", () => ({ replayQueue: vi.fn() }));
// A save can be held open so the hook's generation moves while it runs (persona-fx-lending-r3 F1).
const hold = vi.hoisted(() => ({ gate: null as Promise<void> | null }));
vi.mock("./offlineQueueStore", async (importOriginal) => {
  const actual = await importOriginal<typeof import("./offlineQueueStore")>();
  return { ...actual, saveWorkPackage: vi.fn(async (...args: Parameters<typeof actual.saveWorkPackage>) => {
    if (hold.gate) await hold.gate;
    return actual.saveWorkPackage(...args);
  }) };
});
beforeEach(() => {
  installMemoryIndexedDb();
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("offline")));
});
afterEach(() => { vi.unstubAllGlobals(); hold.gate = null; });

// Two shifts of the same Station, each holding one handover the server never confirmed: neither is selected.
async function twoShifts() {
  for (const lease_id of ["shift-a", "shift-b"]) {
    const queue = await saveWorkPackage("token", "/api/v1", session, { ...lease, lease_id }, work);
    await enqueueCommand(queue.scope, queue.works[0].id, draft());
  }
}

// persona-fx-lending-r2 F3: a lock or idle reset without the destructive confirmation never deletes unsynced work.
it("a plain reset keeps every unsynced shift and counts them; only a confirmed reset deletes them", async () => {
  await twoShifts();
  const { result } = renderHook(() => useKioskQueue("token", "space"));
  await waitFor(() => expect(result.current.pendingOnDevice).toBe(2));
  expect(result.current.queue).toBeNull();
  await act(async () => { await result.current.reset(); });
  expect((await listQueues()).map((queue) => queue.commands.length)).toEqual([1, 1]);
  expect(result.current.pendingOnDevice).toBe(2);
  await act(async () => { await result.current.reset(true); });
  expect(await listQueues()).toEqual([]);
});

it("a plain reset still clears a shift whose handovers all reached the server", async () => {
  await saveWorkPackage("token", "/api/v1", session, { ...lease, lease_id: "empty" }, work);
  await twoShifts();
  const { result } = renderHook(() => useKioskQueue("token", "space"));
  await waitFor(() => expect(result.current.pendingOnDevice).toBe(2));
  await act(async () => { await result.current.reset(); });
  expect((await listQueues()).map((queue) => queue.lease.lease_id).sort()).toEqual(["shift-a", "shift-b"]);
});

// persona-fx-lending-r3 F1: a save overtaken by a lock, discard or recovery switch never deletes the shift's earlier
// unsynced handovers that share its scope.
it("a save overtaken by a generation change keeps the scope's unsynced handovers", async () => {
  const queue = await saveWorkPackage("token", "/api/v1", session, lease, work);
  await enqueueCommand(queue.scope, queue.works[0].id, draft());
  const { result, rerender } = renderHook(({ recovery }) => useKioskQueue("token", "space", recovery),
    { initialProps: { recovery: null as string | null } });
  await waitFor(() => expect(result.current.queue?.scope).toBe(queue.scope));
  let release!: () => void;
  hold.gate = new Promise<void>((resolve) => { release = resolve; });
  let saving!: Promise<void>;
  act(() => { saving = result.current.save(session, lease, { ...work, id: 8 }); });
  rerender({ recovery: "replay-1" });
  await act(async () => { release(); await saving; });
  const kept = await loadQueue(queue.scope);
  expect(kept?.commands).toHaveLength(1);
  expect(kept?.commands[0].status).toBe("queued");
});
