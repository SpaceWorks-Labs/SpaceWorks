// @vitest-environment node
import { afterEach, expect, it, vi } from "vitest";
import { installMemoryIndexedDb } from "../../test/memoryIndexedDb";
import { requestValue, transactionDone } from "../../lib/encryptedIndexedDb";
import { openQueueDb } from "./offlineQueueDb";
import { draft, lease, session, work } from "./offlineTestFixtures";
import { enqueueCommand, listQueues, loadQueue, saveWorkPackage } from "./offlineQueueStore";

afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks(); });

it("drops a corrupt scope without blocking capture on a healthy scope", async () => {
  installMemoryIndexedDb();
  const warning = vi.spyOn(console, "warn").mockImplementation(() => {});
  const healthy = await saveWorkPackage("station", "/api/v1", session, lease, work);
  const corrupt = await saveWorkPackage("station", "/api/v1", session, { ...lease, lease_id: "second" }, work);
  const db = await openQueueDb();
  const record = await requestValue(db.transaction("records").objectStore("records").get(corrupt.scope));
  const ciphertext = new Uint8Array(record.ciphertext);
  ciphertext[0] ^= 1;
  const tx = db.transaction("records", "readwrite");
  const done = transactionDone(tx);
  tx.objectStore("records").put({ ...record, ciphertext: ciphertext.buffer });
  await done;
  db.close();

  const queued = await enqueueCommand(healthy.scope, healthy.works[0].id, draft());
  expect(queued.commands).toHaveLength(1);
  expect((await listQueues()).map(queue => queue.scope)).toEqual([healthy.scope]);
  expect(await loadQueue(corrupt.scope)).toBeNull();
  expect(warning).toHaveBeenCalledOnce();
});
