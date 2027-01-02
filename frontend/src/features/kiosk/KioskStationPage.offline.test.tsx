import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, afterEach, expect, it, vi } from "vitest";
import { KioskStationPage } from "./KioskStationPage";
import { session, lease, work } from "./offlineTestFixtures";
import type { OfflineQueue } from "./offlineQueueTypes";
import { useKioskQueue } from "./useKioskQueue";
import { endKioskSession, takeOperatorLease } from "./kioskApi";
import { KIOSK_IDLE_RESET_MS } from "./kioskSession";

vi.mock("./useKioskQueue", () => ({ useKioskQueue: vi.fn(), registerKioskSync: vi.fn() }));
vi.mock("./kioskApi", async original => ({ ...await original<typeof import("./kioskApi")>(), endKioskSession: vi.fn().mockResolvedValue(undefined), takeOperatorLease: vi.fn() }));
const reset = vi.fn().mockResolvedValue(undefined);
const hook = { queue: null as OfflineQueue | null, setQueue: vi.fn(), online: false,
  storageError: null, restored: false, save: vi.fn(), refresh: vi.fn(), retry: vi.fn(), reset, discard: vi.fn(),
  select: vi.fn(), pendingOnDevice: 0, keptQueues: [] as OfflineQueue[] };
beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(useKioskQueue).mockReturnValue({ ...hook });
});
afterEach(() => { vi.unstubAllGlobals(); });
function show() {
  return render(<MemoryRouter initialEntries={["/m/space/kiosk/token"]}><Routes>
    <Route path="/m/:slug/kiosk/:stationToken" element={<KioskStationPage />} />
  </Routes></MemoryRouter>);
}
it("cold offline shell refuses unlock, search and capture", () => {
  show();
  expect(screen.getByText("Reconnect to unlock and load this handover")).toBeTruthy();
  expect(screen.queryByLabelText("Station PIN")).toBeNull();
  expect(screen.queryByLabelText("Request number")).toBeNull();
  expect(screen.queryByRole("button", { name: "Queue handover" })).toBeNull();
});
it("restores only the selected encrypted handover and presents pending work as Queued", async () => {
  const queue: OfflineQueue = { version: 1, scope: "scope", token: "token", apiBase: "/api/v1", session, lease,
    works: [{ id: "work", aggregateId: "aggregate", work }], commands: [{
      envelope: { kind: "assign_box", version: 1, client_command_id: "command", aggregate_id: "aggregate", sequence: 1,
        client_created_at: new Date().toISOString(), payload: { request_id: 7, box_code: "box" } },
      workPackageId: "work", evidenceRecordId: null, status: "queued", attempts: 0, nextRetryAt: 0,
      lastFailure: null, result: null, uploaded: false,
    }] };
  vi.mocked(useKioskQueue).mockReturnValue({ ...hook, queue, restored: true });
  show();
  expect(screen.getByRole("row", { name: /Handover 1.*Queued/ })).toBeTruthy();
  expect(screen.queryByLabelText("Request number")).toBeNull();
  expect(screen.queryByRole("button", { name: "Find" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Lock station" }));
  expect(reset).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Discard and lock" }));
  await waitFor(() => expect(reset).toHaveBeenCalledTimes(1));
  expect(reset).toHaveBeenCalledTimes(1);
  // Only the destructive dialog's "Discard and lock" may delete unsynced work.
  expect(reset).toHaveBeenCalledWith(true);
  // The server channel is explicitly ended only after local key/data destruction.
  await vi.waitFor(() => expect(endKioskSession).toHaveBeenCalledWith("token"));
});
it("an expired kept queue grants nothing: the PIN screen counts the handovers that were not saved", () => {
  const past = new Date(Date.now() - 60_000).toISOString();
  const queue: OfflineQueue = { version: 1, scope: "scope", token: "token", apiBase: "/api/v1", session,
    lease: { ...lease, expires_at: past }, works: [{ id: "work", aggregateId: "aggregate", work }], commands: [{
      envelope: { kind: "assign_box", version: 1, client_command_id: "command", aggregate_id: "aggregate", sequence: 1,
        client_created_at: past, payload: { request_id: 7, box_code: "box" } },
      workPackageId: "work", evidenceRecordId: null, status: "queued", attempts: 0, nextRetryAt: 0,
      lastFailure: null, result: null, uploaded: false,
    }] };
  vi.mocked(useKioskQueue).mockReturnValue({ ...hook, queue, restored: true, online: true, keptQueues: [queue], pendingOnDevice: 1 });
  show();
  expect(screen.getByText("1 handover was not saved.")).toBeTruthy();
  expect(screen.getByLabelText("Station PIN")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Queue handover" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Lock station" })).toBeNull();
});
// persona-fx-lending-r3 F2: a plain lock keeps every unsynced queue, and a kept queue grants nothing, so kept work never
// makes the lock ask. persona-fx-lending-r4 F1: unsynced work in a live queue asks, selected or not.
const keptQueue = (scope: string): OfflineQueue => {
  const past = new Date(Date.now() - 60_000).toISOString();
  return { version: 1, scope, token: "token", apiBase: "/api/v1", session,
    lease: { ...lease, expires_at: past }, works: [{ id: "work", aggregateId: "aggregate", work }], commands: [{
      envelope: { kind: "assign_box", version: 1, client_command_id: scope, aggregate_id: "aggregate", sequence: 1,
        client_created_at: past, payload: { request_id: 7, box_code: "box" } },
      workPackageId: "work", evidenceRecordId: null, status: "failed", attempts: 1, nextRetryAt: 0,
      lastFailure: "lease_expired", result: null, uploaded: false }] };
};
function showUnlocked() {
  render(<MemoryRouter initialEntries={[{ pathname: "/m/space/kiosk/token", state: { kiosk: { token: "token", session } } }]}><Routes>
    <Route path="/m/:slug/kiosk/:stationToken" element={<KioskStationPage />} />
  </Routes></MemoryRouter>);
}
it("Lock station with unsynced work in a live shift that is not selected asks before locking", () => {
  // A reload without the `?recovery=` filter would restore that live shift as the only match, without the PIN.
  vi.mocked(useKioskQueue).mockReturnValue({ ...hook, online: true, pendingOnDevice: 2, keptQueues: [] });
  showUnlocked();
  fireEvent.click(screen.getByRole("button", { name: "Lock station" }));
  expect(screen.getByRole("button", { name: "Discard and lock" })).toBeTruthy();
  expect(reset).not.toHaveBeenCalled();
  expect(endKioskSession).not.toHaveBeenCalled();
});
it("the idle lock asks while a live shift that is not selected holds unsynced work", async () => {
  vi.useFakeTimers();
  try {
    vi.mocked(useKioskQueue).mockReturnValue({ ...hook, online: true, pendingOnDevice: 2, keptQueues: [keptQueue("kept")] });
    showUnlocked();
    await act(async () => { vi.advanceTimersByTime(KIOSK_IDLE_RESET_MS + 1_000); });
    expect(screen.getByRole("button", { name: "Discard and lock" })).toBeTruthy();
    expect(reset).not.toHaveBeenCalled();
  } finally { vi.useRealTimers(); }
});
it("the idle lock locks an operator shift while kept evidence is on the device, without discarding it", async () => {
  vi.useFakeTimers();
  try {
    vi.mocked(useKioskQueue).mockReturnValue({ ...hook, online: true, pendingOnDevice: 1, keptQueues: [keptQueue("kept")] });
    vi.mocked(takeOperatorLease).mockResolvedValue(lease);
    showUnlocked();
    fireEvent.click(screen.getByRole("button", { name: "Start operator shift" }));
    await act(async () => { await Promise.resolve(); });
    await act(async () => { vi.advanceTimersByTime(KIOSK_IDLE_RESET_MS + 1_000); });
    expect(screen.queryByRole("button", { name: "Discard and lock" })).toBeNull();
    expect(reset).toHaveBeenCalledTimes(1);
    expect(reset).not.toHaveBeenCalledWith(true);
    await act(async () => { for (let i = 0; i < 6; i += 1) await Promise.resolve(); });
    expect(endKioskSession).toHaveBeenCalledWith("token");
  } finally { vi.useRealTimers(); }
});
it("the idle lock still asks while the live shift holds an unsynced handover", async () => {
  vi.useFakeTimers();
  try {
    const live: OfflineQueue = { ...keptQueue("live"), lease, commands: keptQueue("live").commands.map((command) =>
      ({ ...command, status: "queued", attempts: 0, lastFailure: null })) };
    vi.mocked(useKioskQueue).mockReturnValue({ ...hook, queue: live, online: true, pendingOnDevice: 1 });
    showUnlocked();
    await act(async () => { vi.advanceTimersByTime(KIOSK_IDLE_RESET_MS + 1_000); });
    expect(screen.getByRole("button", { name: "Discard and lock" })).toBeTruthy();
    expect(reset).not.toHaveBeenCalled();
  } finally { vi.useRealTimers(); }
});
it("after unlock, kept shifts that were not opened are listed for the operator to pick", async () => {
  const past = new Date(Date.now() - 60_000).toISOString();
  const kept = (scope: string): OfflineQueue => ({ version: 1, scope, token: "token", apiBase: "/api/v1", session,
    lease: { ...lease, expires_at: past }, works: [{ id: "work", aggregateId: "aggregate", work }], commands: [{
      envelope: { kind: "assign_box", version: 1, client_command_id: scope, aggregate_id: "aggregate", sequence: 1,
        client_created_at: past, payload: { request_id: 7, box_code: "box" } },
      workPackageId: "work", evidenceRecordId: null, status: "failed", attempts: 1, nextRetryAt: 0,
      lastFailure: "lease_expired", result: null, uploaded: false }] });
  const select = vi.fn();
  vi.mocked(useKioskQueue).mockReturnValue({ ...hook, online: true, pendingOnDevice: 2, keptQueues: [kept("a"), kept("b")], select });
  render(<MemoryRouter initialEntries={[{ pathname: "/m/space/kiosk/token", state: { kiosk: { token: "token", session } } }]}><Routes>
    <Route path="/m/:slug/kiosk/:stationToken" element={<KioskStationPage />} />
  </Routes></MemoryRouter>);
  vi.mocked(takeOperatorLease).mockResolvedValue(lease);
  fireEvent.click(screen.getByRole("button", { name: "Start operator shift" }));
  expect(await screen.findByText("2 handovers were not saved.")).toBeTruthy();
  fireEvent.click(screen.getAllByRole("button", { name: "Record them" })[1]);
  expect(select).toHaveBeenCalledWith("b");
});
// persona-fx-lending-r4 F2: the lock ends the shift even when the local reset fails; it deletes nothing on that path.
it("the idle lock ends the shift and shows the PIN screen when the local reset fails", async () => {
  vi.useFakeTimers();
  try {
    const setQueue = vi.fn();
    reset.mockRejectedValueOnce(new Error("idb"));
    vi.mocked(useKioskQueue).mockReturnValue({ ...hook, online: true, setQueue });
    vi.mocked(takeOperatorLease).mockResolvedValue(lease);
    showUnlocked();
    fireEvent.click(screen.getByRole("button", { name: "Start operator shift" }));
    await act(async () => { await Promise.resolve(); });
    await act(async () => { vi.advanceTimersByTime(KIOSK_IDLE_RESET_MS + 1_000); });
    await act(async () => { for (let i = 0; i < 6; i += 1) await Promise.resolve(); });
    expect(reset).toHaveBeenCalledWith(false);
    expect(setQueue).toHaveBeenCalledWith(null);
    expect(endKioskSession).toHaveBeenCalledWith("token");
    expect(screen.getByRole("button", { name: "Unlock station" })).toBeTruthy();
    expect(screen.getByText("Local reset failed. Close this kiosk and reconnect.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Lock station" })).toBeNull();
  } finally { vi.useRealTimers(); }
});
it("Lock station ends the shift and shows the PIN screen when the local reset fails", async () => {
  reset.mockRejectedValueOnce(new Error("idb"));
  vi.mocked(useKioskQueue).mockReturnValue({ ...hook, online: true });
  showUnlocked();
  fireEvent.click(screen.getByRole("button", { name: "Lock station" }));
  expect(await screen.findByText("Local reset failed.")).toBeTruthy();
  expect(endKioskSession).toHaveBeenCalledWith("token");
  expect(screen.getByRole("button", { name: "Unlock station" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Lock station" })).toBeNull();
});
