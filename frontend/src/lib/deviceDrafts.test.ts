import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { installMemoryIndexedDb } from "../test/memoryIndexedDb";
import { notifySessionCleared } from "./api/sessionContext";
import { clearDeviceDraft, heldDraft, holdDraft, pruneDeviceDrafts, readDeviceDraft, saveDeviceDraft } from "./deviceDrafts";

const person = vi.hoisted(() => ({ id: "3" }));
vi.mock("./api/sessionTokens", () => ({ getSessionOwner: () => person.id }));

const later = "2999-01-01T00:00:00Z";
let deleted: string[] = [];
beforeEach(() => {
  person.id = "3";
  const databases = installMemoryIndexedDb(); deleted = [];
  Object.assign(indexedDB, { deleteDatabase: (name: string) => { deleted.push(name); databases.delete(name); } });
});
afterEach(() => { notifySessionCleared("person"); vi.useRealTimers(); vi.unstubAllGlobals(); });

it("keeps drafts per person and round, and removes only the one that was sent", async () => {
  await saveDeviceDraft("judge:a:1", 7, later, { notes: "Neat wiring" });
  await saveDeviceDraft("judge:a:1", 8, later, { notes: "Fast" });
  await clearDeviceDraft("judge:a:1", 7);
  expect(await readDeviceDraft("judge:a:1", 7)).toBeNull();
  expect(await readDeviceDraft("judge:a:1", 8)).toEqual({ notes: "Fast" });
  expect(await readDeviceDraft("judge:b:1", 8)).toBeNull();
});

it("drops the drafts of a round that has closed, and follows a closing time that moved", async () => {
  await saveDeviceDraft("round", 7, new Date(Date.now() + 60_000).toISOString(), { notes: "x" });
  vi.useFakeTimers({ toFake: ["Date"], now: Date.now() + 120_000 });
  expect(await readDeviceDraft("round", 7, later)).toEqual({ notes: "x" });
  await pruneDeviceDrafts();
  expect(await readDeviceDraft("round", 7, later)).toBeNull();
});

it("goes on sign-out and when another person signs in, but not when a session only ran out", async () => {
  await saveDeviceDraft("mine", 7, later, { notes: "mine" });
  notifySessionCleared("person", "expired");
  expect(await readDeviceDraft("mine", 7)).toEqual({ notes: "mine" });
  notifySessionCleared("person", "signed_in");
  expect(await readDeviceDraft("mine", 7)).toEqual({ notes: "mine" });
  person.id = "4"; notifySessionCleared("person", "signed_in");
  expect(await readDeviceDraft("mine", 7)).toBeNull();
  notifySessionCleared("person");
  expect(deleted).toEqual(["spaceworks-mentor-round-drafts-v1"]);
});

it("writes what is held after a pause, and nothing after a sign-out", async () => {
  const done = vi.fn();
  holdDraft("mine", 7, later, { notes: "typed" }, done);
  expect(heldDraft("mine", 7)).toEqual({ notes: "typed" });
  await vi.waitFor(() => expect(done).toHaveBeenCalledWith(true), { timeout: 3000 });
  expect(await readDeviceDraft("mine", 7)).toEqual({ notes: "typed" });
  holdDraft("mine", 8, later, { notes: "late" });
  notifySessionCleared("person");
  await new Promise(resolve => setTimeout(resolve, 400));
  expect(heldDraft("mine", 8)).toBeNull();
  expect(await readDeviceDraft("mine", 8)).toBeNull();
});
