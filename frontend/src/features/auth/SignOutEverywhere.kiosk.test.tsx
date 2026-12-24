import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { installMemoryIndexedDb } from "../../test/memoryIndexedDb";
import { clearAccessToken, setAccessToken } from "../../lib/api/sessionTokens";
import { setRouteSessionContext } from "../../lib/api/sessionContext";
import { queryClientForContext } from "../../lib/queryClient";
import { enqueueCommand, listQueues, loadQueue, readEvidence, saveWorkPackage, updateCommand } from "../kiosk/offlineQueueStore";
import { draft, lease, session, work } from "../kiosk/offlineTestFixtures";
import type { ReplayEnvelope } from "../kiosk/kioskReplayApi";
import { SignOutEverywhere } from "./SignOutEverywhere";

// Real encrypted queue store (no module mock): sign-out must never delete unsynced kiosk evidence.
vi.mock("../staff/eventCheckInOfflineStore", () => ({ wipeOfflineScopes: vi.fn(async () => undefined) }));

const token = (user: number) => `header.${btoa(JSON.stringify({ user_id: user, sid: "session-id", surface: "person" }))}.signature`;

beforeEach(async () => {
  installMemoryIndexedDb();
  await clearAccessToken("person");
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ web_sessions: 1, devices: 0 }),
    { status: 200, headers: { "Content-Type": "application/json" } })));
});
afterEach(() => { vi.unstubAllGlobals(); });

async function shift(lease_id: string, actor_id: number) {
  return saveWorkPackage("token", "/api/v1", session, { ...lease, lease_id, actor_id }, work);
}

// persona-fx-lending-r3 F1 (decision 2177).
it("stops the operator's unsynced queue and keeps its photo, deletes their synced queue, leaves others alone", async () => {
  const mine = await shift("unsynced", 3);
  const image = new Blob(["RETURN-PHOTO"], { type: "image/jpeg" });
  const ret: ReplayEnvelope = { ...draft(), kind: "reviewed_return",
    payload: { request_id: 7, remark: "Back on the shelf", box_code: "BOX-1", resolutions: [] },
    evidence: { evidence_type: "return", content_type: image.type, size_bytes: image.size } };
  const queued = await enqueueCommand(mine.scope, mine.works[0].id, ret, image);
  const synced = await shift("synced", 3);
  const done = await enqueueCommand(synced.scope, synced.works[0].id, draft());
  await updateCommand(synced.scope, done.commands[0].envelope.client_command_id, { status: "succeeded" });
  const theirs = await shift("other-actor", 4);
  await enqueueCommand(theirs.scope, theirs.works[0].id, draft());

  setRouteSessionContext("person"); setAccessToken(token(3), "person");
  render(<MemoryRouter initialEntries={["/security"]}><QueryClientProvider client={queryClientForContext("person")}>
    <Routes><Route path="/security" element={<SignOutEverywhere signInHref="/sign-in" />} />
      <Route path="/sign-in" element={<p>Signed out</p>} /></Routes>
  </QueryClientProvider></MemoryRouter>);
  fireEvent.click(screen.getByRole("button", { name: "Sign out everywhere" }));
  fireEvent.click(within(screen.getByRole("dialog", { name: "Sign out everywhere?" })).getByRole("button", { name: "Sign out everywhere" }));
  await screen.findByText("Signed out");

  const kept = await loadQueue(mine.scope);
  expect(kept?.commands).toHaveLength(1);
  expect(kept?.stoppedAt).toBeTruthy();
  expect(kept?.stopReason).toBe("signed_out");
  expect(new TextDecoder().decode(await readEvidence(mine.scope, queued.commands[0].evidenceRecordId!))).toBe("RETURN-PHOTO");
  expect(await loadQueue(synced.scope)).toBeNull();
  const other = await loadQueue(theirs.scope);
  expect(other?.commands).toHaveLength(1);
  expect(other?.stoppedAt).toBeUndefined();
  expect((await listQueues()).map((queue) => queue.scope).sort()).toEqual([mine.scope, theirs.scope].sort());
});
