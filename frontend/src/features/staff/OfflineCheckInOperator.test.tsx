import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { Profiler } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api";
import { formatLocale } from "../../lib/format";
import { clearAccessToken, setAccessToken } from "../../lib/api/sessionTokens";
import { OfflineCheckInOperator } from "./OfflineCheckInOperator";
import type { OfflineRoster, QueuedCheckIn, SyncResponse } from "./eventCheckInOfflineApi";
import type { OfflineCheckInState } from "./eventCheckInOfflineStore";

// The encrypted store is covered by its own tests; here it is a plain in-memory map keyed by scope.
const { store, record, elsewhere, fails, prune } = vi.hoisted(() => ({ prune: vi.fn(), store: new Map<string, unknown>(), record: vi.fn(), elsewhere: { count: 0 }, fails: { prune: false, remove: false, load: false, held: undefined as Promise<void> | undefined } }));
vi.mock("./eventCheckInOfflineStore", async () => ({
  ...await vi.importActual<typeof import("./eventCheckInOfflineStore")>("./eventCheckInOfflineStore"),
  pruneExpiredOfflineStates: async () => { prune(); if (fails.prune) throw new DOMException("full", "QuotaExceededError"); },
  loadOfflineState: async (scope: string) => { await fails.held; if (fails.load) throw new Error("unreadable"); return store.get(scope) ?? null; },
  saveOfflineRoster: async (scope: string, roster: OfflineRoster, isCurrent: () => boolean) => { if (!isCurrent()) return null; const s = { roster, operations: [], conflicts: [], lastSyncedAt: null, badgeReceipts: [] }; store.set(scope, s); return s; },
  queueOfflineCheckIn: async (scope: string, op: QueuedCheckIn) => { const s = store.get(scope) as OfflineCheckInState; const n = { ...s, operations: [...s.operations, op] }; store.set(scope, n); return n; },
  queueBadgeReceipt: async (scope: string, receipt: unknown) => { const s = store.get(scope) as OfflineCheckInState; const n = { ...s, badgeReceipts: [...(s.badgeReceipts ?? []), receipt] }; store.set(scope, n); return n; },
  applySyncResults: async (scope: string, results: Array<{ operation_id: string; outcome: string }>, at: string, sent: Array<{ operation_id?: string }> = []) => {
    const s = store.get(scope) as OfflineCheckInState;
    const done = new Set(results.map((r) => r.operation_id)); const sentIds = new Set(sent.map((r) => r.operation_id));
    const n = { ...s, operations: s.operations.filter((o) => !done.has(o.operation_id)), badgeReceipts: (s.badgeReceipts ?? []).filter((r) => !sentIds.has((r as { operation_id?: string }).operation_id)), conflicts: results.filter((r) => r.outcome !== "applied"), lastSyncedAt: at }; store.set(scope, n); return n; },
  wipeOfflineScopes: async () => undefined,
  wipeOfflineState: async (scope: string) => { store.delete(scope); },
  removeOfflineNames: async (scope: string) => {
    if (fails.remove) throw new DOMException("full", "QuotaExceededError");
    const s = store.get(scope) as OfflineCheckInState | undefined;
    if (!s?.operations.length) store.delete(scope); else store.set(scope, { ...s, namesRemoved: true, roster: { ...s.roster, registrations: [] } }); },
  noteConflicts: async (scope: string) => { const s = store.get(scope) as OfflineCheckInState; if (s.namesRemoved && !s.operations.length) store.delete(scope); else store.set(scope, { ...s, conflicts: [] }); },
  countUnsentOfOtherAccounts: async () => elsewhere.count,
  refuseOfflineState: async (scope: string, refusal: string) => {
    const s = store.get(scope) as OfflineCheckInState | undefined;
    if (!s?.operations.length) { store.delete(scope); return null; }
    const n = { ...s, namesRemoved: true, refusal, roster: { ...s.roster, registrations: [] } }; store.set(scope, n); return n; },
}));
vi.mock("../../components/card-print", () => ({ usePrintReceipts: () => ({ record }) }));
vi.mock("./eventBadges/DeskPrintSheet", () => ({ DeskPrintSheet: ({ badge, onSkip, onPrinted }: { badge: { registration_id: number }; onSkip: () => void; onPrinted: (i: { stock: string; role: string }) => void }) =>
  <div>print sheet for {badge.registration_id}<button type="button" onClick={onSkip}>skip print</button><button type="button" onClick={() => onPrinted({ stock: "a6", role: "attendee" })}>printed</button></div> }));

const SCOPE = "event:9";
const roster = (over: Partial<OfflineRoster> = {}): OfflineRoster => ({
  lease_token: "l", lease_id: "id", server_time: "2026-11-01T00:00:00Z", issued_at: "2026-11-01T00:00:00Z", expires_at: "2999-01-01T00:00:00Z",
  scan_opens_at: "2026-11-01T00:00:00Z", scan_closes_at: "2999-01-01T00:00:00Z", sync_deadline: "2999-01-01T00:00:00Z",
  event: { id: 9, title: "Fest", starts_at: "2026-11-01T00:00:00Z", ends_at: "2999-01-01T00:00:00Z" },
  registrations: [{ registration_id: 1, checkin_token: "TOKEN-ONE", name: "Asha Rao", host_waiver_state: "missing" },
    { registration_id: 2, checkin_token: "TOKEN-TWO", name: "Bo Lee", host_waiver_state: "on_file", badge: { registration_id: 2 } as never }], ...over });
const seed = (over: Partial<OfflineCheckInState> = {}, r: Partial<OfflineRoster> = {}) =>
  store.set(SCOPE, { roster: roster(r), operations: [], conflicts: [], lastSyncedAt: null, badgeReceipts: [], ...over });

type Props = Partial<Parameters<typeof OfflineCheckInOperator>[0]>;
let download: ReturnType<typeof vi.fn>;
let synchronize: ReturnType<typeof vi.fn>;
async function mount(props: Props = {}) {
  const view = render(<OfflineCheckInOperator scope={SCOPE} download={download as never} synchronize={synchronize as never} {...props} />);
  await act(async () => { await Promise.resolve(); });
  return view;
}
async function scan(value: string) {
  fireEvent.click(screen.getByRole("button", { name: "Scan offline" }));
  fireEvent.change(await screen.findByLabelText("Find an offline check-in code"), { target: { value } });
  fireEvent.click(screen.getByRole("button", { name: "Find" }));
}
const setOnline = (value: boolean) => Object.defineProperty(navigator, "onLine", { configurable: true, value });

beforeEach(() => {
  elsewhere.count = 0; Object.assign(fails, { prune: false, remove: false, load: false, held: undefined }); store.clear(); record.mockReset(); setOnline(true);
  download = vi.fn(async () => roster());
  synchronize = vi.fn(async (): Promise<SyncResponse> => ({ recorded_at: "2026-11-02T00:00:00Z", results: [] }));
});
afterEach(() => setOnline(true));

describe("empty and download states", () => {
  it("speaks only of this event's list, once the store was read and nobody else's check-ins wait (screens-01b-r5 F1)", async () => {
    const nothing = "No attendee list for this event is stored on this device.";
    let release = () => {};
    fails.held = new Promise<void>(resolve => { release = resolve; });
    const view = await mount();
    expect(screen.queryByText(nothing)).toBeNull();
    expect(screen.queryByText(/recorded under another account/)).toBeNull();
    await act(async () => { release(); });
    expect(await screen.findByText(nothing)).toBeVisible();
    view.unmount();
    elsewhere.count = 2;
    await mount();
    expect(await screen.findByText(/2 check-ins recorded under another account/)).toBeVisible();
    expect(screen.queryByText(nothing)).toBeNull();
  });

  it("says nothing is stored and offers Download roster; downloading stores it", async () => {
    await mount();
    expect(screen.getByText("No attendee list for this event is stored on this device.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Wipe attendee data/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Download roster" }));
    expect(await screen.findByRole("button", { name: "Refresh roster" })).toBeInTheDocument();
    expect(download).toHaveBeenCalledTimes(1);
    expect(screen.getByText(/0.*queued · Last sync never/)).toBeInTheDocument();
  });
  it("downloads once automatically when asked to and nothing is stored", async () => {
    await mount({ autoDownload: true });
    await waitFor(() => expect(download).toHaveBeenCalledTimes(1));
    expect(await screen.findByRole("button", { name: "Refresh roster" })).toBeInTheDocument();
  });
  it("does not auto-download when a roster is already stored (regression: it fired before the stored state loaded)", async () => {
    seed();
    await mount({ autoDownload: true });
    expect(await screen.findByRole("button", { name: "Refresh roster" })).toBeInTheDocument();
    expect(download).not.toHaveBeenCalled();
  });
  it.each([400, 403, 410])("a %s from the server wipes the device and shows the message", async (status) => {
    seed();
    download.mockRejectedValueOnce(new StructuredApiError(status, { detail: "Lease revoked", code: "lease_revoked" }));
    await mount();
    fireEvent.click(screen.getByRole("button", { name: "Refresh roster" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Lease revoked");
    expect(store.has(SCOPE)).toBe(false);
    expect(screen.getByText("No attendee list for this event is stored on this device.")).toBeInTheDocument();
  });
  it("a 404 (no staff role left) removes the names and says why, on Refresh and on a scan of an unknown code (unit-scope-wider-1-r3 F2)", async () => {
    const why = "You can no longer check guests in for this event. Ask its organizer.";
    download.mockRejectedValue(new StructuredApiError(404, { detail: "Not found.", code: "not_found" }));
    seed();
    const view = await mount();
    fireEvent.click(screen.getByRole("button", { name: "Refresh roster" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(why);
    expect(store.has(SCOPE)).toBe(false);
    expect(screen.queryByRole("button", { name: "Scan offline" })).toBeNull();
    view.unmount();
    seed();
    await mount();
    await scan("UNKNOWN");
    expect(await screen.findByText(why)).toBeVisible();
    expect(store.has(SCOPE)).toBe(false);
  });
  it("keeps stored data on a transient failure and falls back to a generic message for non-errors", async () => {
    seed();
    download.mockRejectedValueOnce(new Error("Network down"));
    await mount();
    fireEvent.click(screen.getByRole("button", { name: "Refresh roster" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Network down");
    expect(store.has(SCOPE)).toBe(true);
    download.mockRejectedValueOnce("weird");
    fireEvent.click(screen.getByRole("button", { name: "Refresh roster" }));
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("Could not download roster."));
  });
  it("shows the online/offline wording and follows connection events", async () => {
    await mount();
    expect(screen.getByText("Online · attendee names are encrypted on this device.")).toBeInTheDocument();
    setOnline(false);
    act(() => { window.dispatchEvent(new Event("offline")); });
    expect(screen.getByText("Offline · attendee names are encrypted on this device.")).toBeInTheDocument();
  });
  it("reloads the stored state when the page becomes visible again", async () => {
    await mount();
    seed();
    Object.defineProperty(document, "hidden", { configurable: true, value: false });
    act(() => { document.dispatchEvent(new Event("visibilitychange")); });
    expect(await screen.findByRole("button", { name: "Refresh roster" })).toBeInTheDocument();
  });
});

describe("scanning", () => {
  // aud-a11y F7: the desk scrolls the found person into view instantly when the OS asks for reduced motion.
  it("scrolls without animation when reduced motion is requested", async () => {
    const matchMedia = window.matchMedia;
    const scrollIntoView = vi.fn();
    const original = Element.prototype.scrollIntoView;
    window.matchMedia = vi.fn((query: string) => ({ matches: query.includes("reduce"), media: query, onchange: null,
      addListener: vi.fn(), removeListener: vi.fn(), addEventListener: vi.fn(), removeEventListener: vi.fn(), dispatchEvent: vi.fn() }));
    Element.prototype.scrollIntoView = scrollIntoView;
    try {
      seed();
      await mount();
      await scan("TOKEN-ONE");
      expect(await screen.findByText("Asha Rao")).toBeInTheDocument();
      expect(scrollIntoView.mock.calls.length).toBeGreaterThan(0);
      expect(scrollIntoView.mock.calls.every(([options]) => options.behavior === "auto")).toBe(true);
    } finally {
      window.matchMedia = matchMedia;
      Element.prototype.scrollIntoView = original;
    }
  });
  it("matches a code case-insensitively, shows the person with the waiver state, and cancel clears it", async () => {
    seed();
    await mount();
    await scan("  token-one ");
    expect(await screen.findByText("Asha Rao")).toBeInTheDocument();
    expect(screen.getByText("Waiver: missing")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByText("Asha Rao")).toBeNull();
  });
  it("rejects an expired roster before looking anything up", async () => {
    seed();
    await mount();
    fireEvent.click(screen.getByRole("button", { name: "Scan offline" }));
    const box = await screen.findByLabelText("Find an offline check-in code");
    // The roster runs out while the scanner is open.
    vi.useFakeTimers({ toFake: ["Date"], now: new Date("3000-01-01T00:00:00Z") });
    try {
      fireEvent.change(box, { target: { value: "TOKEN-ONE" } });
      fireEvent.click(screen.getByRole("button", { name: "Find" }));
      expect(await screen.findByRole("alert")).toHaveTextContent("The offline roster expired. Download it again.");
      expect(screen.queryByText("Asha Rao")).toBeNull();
      expect(screen.queryByRole("button", { name: "Scan offline" })).toBeNull();
    } finally { vi.useRealTimers(); }
  });
  it("refreshes the roster online for a code it does not know, finding someone added later", async () => {
    seed();
    download.mockResolvedValue(roster({ registrations: [{ registration_id: 3, checkin_token: "LATE", name: "Late Comer", host_waiver_state: "on_file" }] }));
    await mount();
    await scan("late");
    expect(await screen.findByText("Late Comer")).toBeInTheDocument();
    expect(download).toHaveBeenCalledTimes(1);
  });
  it("says it is not a code for this event when the refreshed roster has none, and when offline", async () => {
    seed();
    await mount();
    await scan("NOPE");
    expect(await screen.findByRole("alert")).toHaveTextContent("That is not a check-in code for this event.");
    setOnline(false);
    download.mockClear();
    await scan("NOPE2");
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("That is not a check-in code for this event."));
    expect(download).not.toHaveBeenCalled();
  });
  it("tolerates a failed refresh and reports not-a-code", async () => {
    seed();
    download.mockRejectedValue(new Error("boom"));
    await mount();
    await scan("NOPE");
    expect(await screen.findByRole("alert")).toHaveTextContent("That is not a check-in code for this event.");
  });
  it("refuses to refresh the roster while check-ins or receipts are waiting to sync", async () => {
    seed({ operations: [{ operation_id: "o", checkin_token: "TOKEN-ONE", reported_occurred_at: "2026-11-01T00:00:00Z" }] });
    await mount();
    await scan("UNKNOWN");
    expect(await screen.findByRole("alert")).toHaveTextContent("Synchronize first, then refresh the roster to include people added since it was downloaded.");
    expect(download).not.toHaveBeenCalled();
  });
  it("does not refresh the roster over unsent check-ins and says why (screens-01b F2)", async () => {
    seed({ operations: [{ operation_id: "o", checkin_token: "TOKEN-ONE", reported_occurred_at: "2026-11-01T00:00:00Z" }] });
    await mount();
    const button = await screen.findByRole("button", { name: "Refresh roster" });
    expect(button).toHaveAccessibleDescription("Synchronize first. Check-ins saved on this device have not been sent yet.");
    fireEvent.click(button);
    expect(download).not.toHaveBeenCalled();
    expect((store.get(SCOPE) as OfflineCheckInState).operations).toHaveLength(1);
  });
  it("notices check-ins queued by a second tab when Refresh is pressed", async () => {
    seed();
    await mount();
    seed({ operations: [{ operation_id: "o", checkin_token: "TOKEN-ONE", reported_occurred_at: "2026-11-01T00:00:00Z" }] });
    fireEvent.click(screen.getByRole("button", { name: "Refresh roster" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Synchronize first.");
    expect(download).not.toHaveBeenCalled();
    expect((store.get(SCOPE) as OfflineCheckInState).operations).toHaveLength(1);
  });
  it("Done closes the scanner", async () => {
    seed();
    await mount();
    fireEvent.click(screen.getByRole("button", { name: "Scan offline" }));
    fireEvent.click(await screen.findByRole("button", { name: "Done" }));
    expect(screen.queryByLabelText("Find an offline check-in code")).toBeNull();
  });
});

describe("confirming attendance", () => {
  it("checks in a guest of another unit offline with the code that was scanned (decision 2330)", async () => {
    seed({}, { code_salt: "salt", registrations: [{ registration_id: 7, checkin_token: "", checkin_fingerprint: "c01859b599df7d40235980d12b03c2f3e5ce522c2908e349fa68d27e3d30487e", name: "", host_waiver_state: "on_file" }] });
    const fetchBadge = vi.fn().mockRejectedValue(new Error("no desk"));
    await mount({ fetchBadge });
    await scan(" SWEC2.FarCode ");
    expect(await screen.findByText("The ticket is valid. This guest is outside your unit, so no name is shown.")).toBeVisible();
    fireEvent.click(await screen.findByRole("button", { name: "Confirm attendance" }));
    await waitFor(() => expect((store.get(SCOPE) as OfflineCheckInState).operations).toHaveLength(1));
    expect((store.get(SCOPE) as OfflineCheckInState).operations[0].checkin_token).toBe("SWEC2.FarCode");
    await waitFor(() => expect(fetchBadge).toHaveBeenCalledWith(7, "SWEC2.FarCode"));
  });

  it("queues a check-in with a fresh operation id and the person's token", async () => {
    seed();
    await mount();
    await scan("TOKEN-ONE");
    fireEvent.click(await screen.findByRole("button", { name: "Confirm attendance" }));
    await waitFor(() => expect((store.get(SCOPE) as OfflineCheckInState).operations).toHaveLength(1));
    const op = (store.get(SCOPE) as OfflineCheckInState).operations[0];
    expect(op.checkin_token).toBe("TOKEN-ONE");
    expect(op.operation_id).toMatch(/[0-9a-f-]{36}/);
    await waitFor(() => expect(screen.getByText(/Expires/)).toHaveTextContent("· 1 queued"));
    expect(screen.queryByText("Asha Rao")).toBeNull();
    expect(screen.queryByText(/print sheet/)).toBeNull();
  });
  it("a double tap queues one check-in (screens-01b F18)", async () => {
    seed();
    await mount();
    await scan("TOKEN-ONE");
    const button = await screen.findByRole("button", { name: "Confirm attendance" });
    fireEvent.click(button); fireEvent.click(button);
    await waitFor(() => expect(screen.queryByText("Asha Rao")).toBeNull());
    expect((store.get(SCOPE) as OfflineCheckInState).operations).toHaveLength(1);
  });
  it("is refused once the scan window has closed", async () => {
    seed({}, { scan_closes_at: "2000-01-01T00:00:00Z" });
    await mount();
    await scan("TOKEN-ONE");
    fireEvent.click(await screen.findByRole("button", { name: "Confirm attendance" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The event check-in window has closed.");
    expect((store.get(SCOPE) as OfflineCheckInState).operations).toHaveLength(0);
  });
  it("refuses to queue attendance with a device clock before the lease was issued", async () => {
    seed({}, { issued_at: "2998-01-01T00:00:00Z" });
    await mount();
    await scan("TOKEN-ONE");
    fireEvent.click(await screen.findByRole("button", { name: "Confirm attendance" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Check the device time");
    expect((store.get(SCOPE) as OfflineCheckInState).operations).toHaveLength(0);
  });
  it("prints the roster's own badge when the badge desk is on, then queues the receipt", async () => {
    seed({}, { badges: {} as never });
    await mount();
    await scan("TOKEN-TWO");
    fireEvent.click(await screen.findByRole("button", { name: "Confirm attendance" }));
    expect(await screen.findByText("print sheet for 2")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "printed" }));
    expect(record).toHaveBeenCalledWith({ registration_id: 2, method: "offline", stock: "a6", role: "attendee" });
    fireEvent.click(screen.getByRole("button", { name: "skip print" }));
    expect(screen.queryByText(/print sheet/)).toBeNull();
  });
  it("asks the server for a badge the roster lacks, and ignores a missing badge desk", async () => {
    seed({}, { badges: {} as never });
    const fetchBadge = vi.fn().mockResolvedValue({ badge: { registration_id: 1 } });
    await mount({ fetchBadge });
    await scan("TOKEN-ONE");
    fireEvent.click(await screen.findByRole("button", { name: "Confirm attendance" }));
    expect(await screen.findByText("print sheet for 1")).toBeInTheDocument();
    expect(fetchBadge).toHaveBeenCalledWith(1, "TOKEN-ONE"); // a role limited to one unit prints by the scanned code only
  });
  it("skips printing when the online badge lookup fails or returns no badge, and when offline", async () => {
    seed({}, { badges: {} as never });
    const fetchBadge = vi.fn().mockRejectedValue(new Error("no desk"));
    await mount({ fetchBadge });
    await scan("TOKEN-ONE");
    fireEvent.click(await screen.findByRole("button", { name: "Confirm attendance" }));
    await waitFor(() => expect(fetchBadge).toHaveBeenCalled());
    expect(screen.queryByText(/print sheet/)).toBeNull();
    fetchBadge.mockClear(); setOnline(false);
    await scan("TOKEN-TWO");
    fireEvent.click(await screen.findByRole("button", { name: "Confirm attendance" }));
    await screen.findByText("print sheet for 2");
    expect(fetchBadge).not.toHaveBeenCalled();
  });
});

describe("synchronize", () => {
  const queued: QueuedCheckIn = { operation_id: "op-1", checkin_token: "TOKEN-ONE", reported_occurred_at: "2026-11-01T00:00:00Z" };
  it("is disabled with nothing queued, or when offline", async () => {
    seed();
    await mount();
    expect(screen.getByRole("button", { name: "Synchronize" })).toBeDisabled();
    store.clear(); seed({ operations: [queued] });
    setOnline(false);
    act(() => { window.dispatchEvent(new Event("offline")); });
    expect(screen.getByRole("button", { name: "Synchronize" })).toBeDisabled();
  });
  it("sends the roster, operations and receipts, then shows conflicts and calls onSynchronized", async () => {
    seed({ operations: [queued], badgeReceipts: [{ registration_id: 1, method: "offline" } as never] });
    synchronize.mockResolvedValue({ recorded_at: "2026-11-02T00:00:00Z", results: [{ operation_id: "op-1", outcome: "registration_changed" }] });
    const onSynchronized = vi.fn();
    await mount({ onSynchronized });
    fireEvent.click(screen.getByRole("button", { name: "Synchronize" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("1 synchronization conflict");
    expect(screen.getByText("Registration changed since the roster was downloaded")).toBeInTheDocument();
    expect(synchronize.mock.calls[0][1]).toEqual([queued]);
    expect(synchronize.mock.calls[0][2]).toHaveLength(1);
    expect(onSynchronized).toHaveBeenCalledTimes(1);
    expect(screen.getByText(/Last sync/)).not.toHaveTextContent("never");
  });
  it.each([[403, "permission_denied"], [410, "checkin_lease_expired"], [409, "checkin_lease_window_changed"]])(
    "a %s %s on sync removes the names, never the unsent check-in (decision 2271)", async (status, code) => {
    seed({ operations: [queued] });
    synchronize.mockRejectedValue(new StructuredApiError(status as number, { detail: "Lease unavailable", code: code as string }));
    await mount();
    fireEvent.click(screen.getByRole("button", { name: "Synchronize" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Lease unavailable");
    expect(store.get(SCOPE)).toMatchObject({ operations: [queued], roster: { registrations: [] } });
    expect(screen.getByText("1 record on this device has not been sent yet.")).toBeVisible();
    expect(screen.getByText("The server refused the last attempt: Lease unavailable")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Scan offline" })).toBeNull();
  });
  it("a 404 on sync (no staff role left) removes the names, stops scanning and keeps the unsent check-in with the reason (unit-scope-wider-1-r3 F2)", async () => {
    const why = "You can no longer check guests in for this event. Ask its organizer.";
    seed({ operations: [queued] });
    synchronize.mockRejectedValue(new StructuredApiError(404, { detail: "Not found.", code: "not_found" }));
    await mount();
    fireEvent.click(screen.getByRole("button", { name: "Synchronize" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(why);
    expect(store.get(SCOPE)).toMatchObject({ operations: [queued], roster: { registrations: [] } });
    expect(screen.getByText("1 record on this device has not been sent yet.")).toBeVisible();
    expect(screen.getByText(`The server refused the last attempt: ${why}`)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Scan offline" })).toBeNull();
  });
  it("a 400 on sync keeps the queue and shows the message", async () => {
    seed({ operations: [queued] });
    synchronize.mockRejectedValue(new StructuredApiError(400, { detail: "Invalid batch", code: "invalid" }));
    await mount();
    fireEvent.click(screen.getByRole("button", { name: "Synchronize" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Invalid batch");
    expect((store.get(SCOPE) as OfflineCheckInState).operations).toHaveLength(1);
  });
  const many = (n: number): QueuedCheckIn[] => Array.from({ length: n }, (_, i) => ({ operation_id: `op-${i}`, checkin_token: "TOKEN-ONE", reported_occurred_at: "2026-11-01T00:00:00Z" }));
  const applied = (ops: QueuedCheckIn[]): SyncResponse => ({ recorded_at: "2026-11-02T00:00:00Z", results: ops.map((o) => ({ operation_id: o.operation_id, outcome: "applied" })) as never });
  it("sends 450 queued operations as three sequential requests of 200, 200 and 50, then invalidates once", async () => {
    const ops = many(450);
    seed({ operations: ops });
    synchronize.mockImplementation(async (_r: unknown, batch: QueuedCheckIn[]) => applied(batch));
    const onSynchronized = vi.fn();
    await mount({ onSynchronized });
    fireEvent.click(screen.getByRole("button", { name: "Synchronize" }));
    await waitFor(() => expect(onSynchronized).toHaveBeenCalledTimes(1));
    expect(synchronize.mock.calls.map((c) => (c[1] as QueuedCheckIn[]).length)).toEqual([200, 200, 50]);
    expect(synchronize.mock.calls.flatMap((c) => (c[1] as QueuedCheckIn[]).map((o) => o.operation_id))).toEqual(ops.map((o) => o.operation_id));
    expect((store.get(SCOPE) as OfflineCheckInState).operations).toHaveLength(0);
  });
  it("a failure on batch 2 keeps batches 2 and 3 queued and does not resend batch 1", async () => {
    const ops = many(450);
    seed({ operations: ops });
    synchronize.mockImplementationOnce(async (_r: unknown, batch: QueuedCheckIn[]) => applied(batch))
      .mockRejectedValueOnce(new StructuredApiError(400, { detail: "Invalid batch", code: "invalid" }));
    await mount();
    fireEvent.click(screen.getByRole("button", { name: "Synchronize" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Invalid batch");
    expect(synchronize).toHaveBeenCalledTimes(2);
    expect((store.get(SCOPE) as OfflineCheckInState).operations.map((o) => o.operation_id)).toEqual(ops.slice(200).map((o) => o.operation_id));
    synchronize.mockImplementation(async (_r: unknown, batch: QueuedCheckIn[]) => applied(batch));
    fireEvent.click(screen.getByRole("button", { name: "Synchronize" }));
    await waitFor(() => expect((store.get(SCOPE) as OfflineCheckInState).operations).toHaveLength(0));
    expect(synchronize.mock.calls.slice(2).map((c) => (c[1] as QueuedCheckIn[]).length)).toEqual([200, 50]);
  });
  it("keeps queued check-ins on a transient failure, with a generic fallback message", async () => {
    seed({ operations: [queued] });
    synchronize.mockRejectedValueOnce(new Error("Gateway timeout")).mockRejectedValueOnce(0);
    await mount();
    fireEvent.click(screen.getByRole("button", { name: "Synchronize" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Gateway timeout");
    expect(store.has(SCOPE)).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Synchronize" }));
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("Could not synchronize check-ins."));
  });
});

describe("wipe", () => {
  it("removes attendee data only after confirmation", async () => {
    seed();
    await mount();
    fireEvent.click(screen.getByRole("button", { name: "Wipe attendee data…" }));
    expect(await screen.findByText("Wipe attendee data from this device?")).toBeInTheDocument();
    expect(store.has(SCOPE)).toBe(true);
    const confirm = screen.getByRole("button", { name: "Wipe attendee data" });
    fireEvent.click(confirm);
    await waitFor(() => expect(store.has(SCOPE)).toBe(false));
    expect(await screen.findByText("No attendee list for this event is stored on this device.")).toBeInTheDocument();
  });
});

describe("after the roster expired (screens-01b-r2 F1)", () => {
  const op: QueuedCheckIn = { operation_id: "late", checkin_token: "TOKEN-ONE", reported_occurred_at: "2026-11-01T10:00:00Z" };
  const past = "2026-11-02T00:00:00Z";

  it("offers only Synchronize for what is unsent, until the server's deadline", async () => {
    seed({ operations: [op] }, { expires_at: past });
    synchronize.mockResolvedValue({ recorded_at: "2026-11-03T00:00:00Z", results: [{ operation_id: "late", outcome: "applied" }] });
    await mount();
    expect(screen.getByText("1 record on this device has not been sent yet.")).toBeVisible();
    expect(screen.queryByText("No attendee list for this event is stored on this device.")).toBeNull();
    expect(screen.queryByRole("button", { name: "Scan offline" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Synchronize" }));
    expect(await screen.findByText("Everything on this device was sent. Download the roster to scan again.")).toBeVisible();
    expect(synchronize.mock.calls[0][1]).toEqual([op]);
  });
  it("keeps showing them after the deadline until the person removes them", async () => {
    seed({ operations: [op, { ...op, operation_id: "late-2" }] }, { expires_at: past, sync_deadline: past });
    await mount();
    expect(screen.getByText("2 records were not sent in time, and the server no longer takes them.")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Synchronize" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Remove unsent check-ins…" }));
    expect(store.has(SCOPE)).toBe(true);
    fireEvent.click(await screen.findByRole("button", { name: "Remove unsent check-ins" }));
    expect(await screen.findByText("No attendee list for this event is stored on this device.")).toBeVisible();
    expect(store.has(SCOPE)).toBe(false);
  });
  it("says when another account's check-ins wait on this device", async () => {
    elsewhere.count = 3;
    await mount();
    expect(await screen.findByText(/^3 check-ins recorded under another account are still on this device\./)).toBeVisible();
  });
});

describe("leftovers stay in sight (screens-01b-r3)", () => {
  const op: QueuedCheckIn = { operation_id: "left", checkin_token: "TOKEN-ONE", reported_occurred_at: "2026-11-01T10:00:00Z" };

  it("offline check-in switched off: the names go, the unsent check-in stays and can be removed (F5)", async () => {
    seed({ operations: [op] });
    await mount({ switchedOff: true });
    expect(await screen.findByText("1 record on this device has not been sent yet.")).toBeVisible();
    expect(screen.getByText(/^Offline check-in is switched off for this event/)).toBeVisible();
    expect(JSON.stringify(store.get(SCOPE))).not.toContain("Asha Rao");
    expect(screen.queryByRole("button", { name: "Scan offline" })).toBeNull();
    expect(screen.queryByRole("button", { name: /roster/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Remove unsent check-ins…" }));
    fireEvent.click(await screen.findByRole("button", { name: "Remove unsent check-ins" }));
    await waitFor(() => expect(screen.queryByRole("heading", { name: "Offline-ready check-in" })).toBeNull());
    expect(store.has(SCOPE)).toBe(false);
  });
  it("switched off with nothing unsent shows nothing and keeps no roster (F5)", async () => {
    seed();
    const view = await mount({ switchedOff: true });
    await waitFor(() => expect(store.has(SCOPE)).toBe(false));
    expect(view.container).toBeEmptyDOMElement();
  });
  it("says whose check-in was refused and when, from the list or from what outlived it (P1 F7)", async () => {
    const refused = (operation_id: string, checkin_token: string, occurred_at: string) => ({ operation_id, checkin_token, occurred_at, outcome: "lending_rules" as const });
    seed({ conflicts: [refused("a", "TOKEN-ONE", "2026-11-01T09:00:00Z"), refused("b", "GONE", "2026-11-01T09:05:00Z"), refused("c", "OUTSIDE", "2026-11-01T09:10:00Z")],
      lostGuests: [{ registration_id: 7, checkin_token: "GONE", name: "Cleo Diaz", host_waiver_state: "on_file" }] });
    await mount();
    const rows = within(screen.getByRole("alert")).getAllByRole("listitem");
    expect(rows).toHaveLength(3);
    [["Asha Rao", "2026-11-01T09:00:00Z"], ["Cleo Diaz", "2026-11-01T09:05:00Z"], ["No name on this device", "2026-11-01T09:10:00Z"]].forEach(([name, time], index) => {
      expect(rows[index]).toHaveTextContent(`${name} · ${new Date(time).toLocaleString(formatLocale())}`);
      expect(rows[index]).toHaveTextContent("Someone who manages members can check.");
    });
  });
  it("a page left open lets a refused guest's name go at that refusal's deadline, beside a newer list (P1 F12)", async () => {
    vi.useFakeTimers({ now: new Date("2026-11-02T00:00:00Z") });
    try {
      seed({ conflicts: [{ operation_id: "b", checkin_token: "GONE", occurred_at: "2026-11-01T09:05:00Z", outcome: "lending_rules", names_until: "2026-11-02T01:00:00Z" }],
        lostGuests: [{ registration_id: 7, checkin_token: "GONE", name: "Cleo Diaz", host_waiver_state: "on_file" }] },
        { expires_at: "2026-11-03T00:00:00Z", sync_deadline: "2026-11-04T00:00:00Z" });
      await mount();
      prune.mockClear();
      await act(async () => { await vi.advanceTimersByTimeAsync(3_590_000); });
      expect(prune).not.toHaveBeenCalled();
      expect(screen.getByRole("alert")).toHaveTextContent("Cleo Diaz");
      store.set(SCOPE, { ...store.get(SCOPE) as OfflineCheckInState, lostGuests: undefined }); // what the clean-up leaves
      await act(async () => { await vi.advanceTimersByTimeAsync(12_000); });
      expect(prune).toHaveBeenCalled();
      expect(screen.getByRole("alert")).toHaveTextContent("No name on this device");
      expect(screen.getByRole("button", { name: "Scan offline" })).toBeVisible();
    } finally { vi.useRealTimers(); }
  });
  describe("a scan in progress when a deadline passes (P1 F15)", () => {
    beforeEach(() => { vi.useFakeTimers({ now: new Date("2026-11-02T00:00:00Z") }); });
    afterEach(() => { vi.useRealTimers(); });
    const listed = { expires_at: "2026-11-02T03:00:00Z", sync_deadline: "2026-11-04T00:00:00Z" };
    const pass = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });
    async function openAndScan(conflicts: OfflineCheckInState["conflicts"] = []) {
      seed({ conflicts }, listed);
      await mount();
      fireEvent.click(screen.getByRole("button", { name: "Scan offline" }));
      await pass(0);
      fireEvent.change(screen.getByLabelText("Find an offline check-in code"), { target: { value: "TOKEN-TWO" } });
      fireEvent.click(screen.getByRole("button", { name: "Find" }));
      await pass(0);
      expect(screen.getByRole("button", { name: "Confirm attendance" })).toBeVisible();
    }

    it("a refusal's deadline leaves the scanned guest and the open scanner alone", async () => {
      await openAndScan([{ operation_id: "b", checkin_token: "GONE", occurred_at: "2026-11-01T09:05:00Z", outcome: "lending_rules", names_until: "2026-11-02T01:00:00Z" }]);
      fireEvent.click(screen.getByRole("button", { name: "Scan offline" }));
      prune.mockClear();
      await pass(3_662_000);
      expect(prune).toHaveBeenCalled();
      expect(screen.getByRole("button", { name: "Confirm attendance" })).toBeVisible();
      expect(screen.getByLabelText("Find an offline check-in code")).toBeVisible();
      expect(screen.queryByText(/was NOT checked in/)).toBeNull();
      fireEvent.click(screen.getByRole("button", { name: "Confirm attendance" }));
      await pass(0);
      expect((store.get(SCOPE) as OfflineCheckInState).operations.map(item => item.checkin_token)).toEqual(["TOKEN-TWO"]);
    });
    it("the end of the list closes both and says that this guest was not checked in", async () => {
      await openAndScan();
      await pass(3 * 3_600_000 + 62_000);
      expect(screen.queryByRole("button", { name: "Confirm attendance" })).toBeNull();
      expect(screen.getByText(/The guest you scanned last was NOT checked in/)).toBeVisible();
      expect((store.get(SCOPE) as OfflineCheckInState).operations).toEqual([]);
    });
    it("the end of the list without a scanned guest says nothing about one", async () => {
      seed({}, listed);
      await mount();
      await pass(3 * 3_600_000 + 62_000);
      expect(screen.queryByText(/was NOT checked in/)).toBeNull();
    });
  });
  describe("a scanned guest never waits behind a button that does nothing (P1 F16 to F18)", () => {
    const missed = /The guest you scanned last was NOT checked in/;
    const queued: QueuedCheckIn = { operation_id: "op-1", checkin_token: "OTHER", reported_occurred_at: "2026-11-01T00:00:00Z" };
    const tokens = () => (store.get(SCOPE) as OfflineCheckInState).operations.map(item => item.checkin_token);
    const confirmButton = () => screen.queryByRole("button", { name: "Confirm attendance" });
    async function scanned(value: string) {
      await scan(value);
      await waitFor(() => expect(confirmButton()).toBeVisible());
    }

    it("the card goes with the save, not with the badge, and the next guest can be confirmed (F16)", async () => {
      seed();
      const answers: Array<(value: unknown) => void> = [];
      await mount({ fetchBadge: vi.fn(() => new Promise(resolve => { answers.push(resolve); })) as never });
      await scanned("TOKEN-ONE");
      await act(async () => { fireEvent.click(confirmButton()!); });
      expect(tokens()).toEqual(["TOKEN-ONE"]);
      expect(confirmButton()).toBeNull();
      await scanned("TOKEN-TWO");
      await act(async () => { fireEvent.click(confirmButton()!); });
      expect(tokens()).toEqual(["TOKEN-ONE", "TOKEN-TWO"]);
      expect(screen.queryByText(missed)).toBeNull();
      await act(async () => { answers[1]({ badge: { registration_id: 2 } }); });
      await act(async () => { answers[0]({ badge: { registration_id: 1 } }); });
      expect(screen.getByText("print sheet for 2")).toBeVisible();
    });
    it.each([["open", true], ["still on its way", false]])("a badge %s when the list ends is not shown any more (F16)", async (_how, early) => {
      vi.useFakeTimers({ now: new Date("2026-11-02T00:00:00Z") });
      try {
        const pass = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });
        seed({}, { expires_at: "2026-11-02T01:00:00Z", sync_deadline: "2026-11-04T00:00:00Z" });
        let answer: (value: unknown) => void = () => {};
        await mount({ fetchBadge: vi.fn(() => new Promise(resolve => { answer = resolve; })) as never });
        fireEvent.click(screen.getByRole("button", { name: "Scan offline" }));
        await pass(0);
        fireEvent.change(screen.getByLabelText("Find an offline check-in code"), { target: { value: "TOKEN-ONE" } });
        fireEvent.click(screen.getByRole("button", { name: "Find" }));
        await pass(0);
        fireEvent.click(confirmButton()!);
        await pass(0);
        if (early) { answer({ badge: { registration_id: 1 } }); await pass(0); expect(screen.getByText("print sheet for 1")).toBeVisible(); }
        await pass(3_662_000);
        if (!early) { answer({ badge: { registration_id: 1 } }); await pass(0); }
        expect(screen.queryByText(/print sheet/)).toBeNull();
        expect(screen.queryByText(missed)).toBeNull();
      } finally { vi.useRealTimers(); }
    });
    it("a list removed in another tab closes the card and says so (F17)", async () => {
      seed();
      await mount();
      await scanned("TOKEN-ONE");
      store.delete(SCOPE);
      await act(async () => { document.dispatchEvent(new Event("visibilitychange")); });
      expect(await screen.findByText(missed)).toBeVisible();
      expect(confirmButton()).toBeNull();
    });
    it.each([403, 404, 410])("a %s on sending says it beside the reason (F18)", async (status) => {
      seed({ operations: [queued] });
      synchronize.mockRejectedValue(new StructuredApiError(status, { detail: "Lease unavailable", code: "refused" }));
      await mount({ explain: () => "the reason" });
      await scanned("TOKEN-ONE");
      await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Synchronize" })); });
      expect(await screen.findByText(missed)).toBeVisible();
      expect(screen.getByText("the reason")).toBeVisible();
      expect(confirmButton()).toBeNull();
      expect(tokens()).toEqual(["OTHER"]);
    });
    it.each([["Refresh roster", async () => { fireEvent.click(screen.getByRole("button", { name: "Refresh roster" })); }], ["a scan of an unknown code", () => scan("UNKNOWN")]])(
      "a refused download by %s says it too (F18)", async (_how, start) => {
      seed();
      download.mockRejectedValue(new StructuredApiError(403, { detail: "Lease revoked", code: "refused" }));
      await mount();
      await scanned("TOKEN-ONE");
      await act(async () => { await start(); });
      expect(await screen.findByText(missed)).toBeVisible();
      expect(screen.getByText("Lease revoked")).toBeVisible();
      expect(confirmButton()).toBeNull();
    });
  });
  describe("the deadline is held against the clock (P1 F14)", () => {
    const START = new Date("2026-11-02T00:00:00Z").getTime(), HOUR = 3_600_000;
    beforeEach(() => { vi.useFakeTimers({ now: START }); });
    afterEach(() => { vi.useRealTimers(); });
    const pass = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });
    /** A refusal due at 01:00 beside a list until the next day. */
    async function open() {
      seed({ conflicts: [{ operation_id: "b", checkin_token: "GONE", occurred_at: "2026-11-01T09:05:00Z", outcome: "lending_rules", names_until: "2026-11-02T01:00:00Z" }],
        lostGuests: [{ registration_id: 7, checkin_token: "GONE", name: "Cleo Diaz", host_waiver_state: "on_file" }] },
        { expires_at: "2026-11-03T00:00:00Z", sync_deadline: "2026-11-04T00:00:00Z" });
      const view = await mount();
      prune.mockClear();
      return view;
    }
    const cleaned = () => store.set(SCOPE, { ...store.get(SCOPE) as OfflineCheckInState, lostGuests: undefined });

    it("a clock set back an hour does not lose the deadline", async () => {
      await open();
      await pass(HOUR / 2);
      vi.setSystemTime(START - HOUR / 2);
      await pass(HOUR);
      expect(prune).not.toHaveBeenCalled();
      expect(screen.getByRole("alert")).toHaveTextContent("Cleo Diaz");
      cleaned();
      await pass(HOUR / 2 + 61_000);
      expect(prune).toHaveBeenCalledTimes(1);
      expect(screen.getByRole("alert")).not.toHaveTextContent("Cleo Diaz");
    });
    it("a clock that jumped ahead, as after sleep, is noticed within a minute", async () => {
      await open();
      await pass(60_000);
      vi.setSystemTime(START + 2 * HOUR);
      cleaned();
      await pass(60_000);
      expect(prune).toHaveBeenCalledTimes(1);
      expect(screen.getByRole("alert")).not.toHaveTextContent("Cleo Diaz");
    });
    it("a clean-up that failed is tried again, and then rests", async () => {
      await open();
      prune.mockImplementation(() => { throw new Error("locked"); });
      await pass(HOUR + 2_000);
      expect(prune).toHaveBeenCalled();
      prune.mockReset(); cleaned();
      await pass(60_000);
      expect(prune).toHaveBeenCalledTimes(1);
      await pass(HOUR);
      expect(prune).toHaveBeenCalledTimes(1);
    });
    it("does nothing while nothing is due", async () => {
      const view = await open();
      const rendered = vi.fn();
      view.rerender(<Profiler id="offline" onRender={rendered}><OfflineCheckInOperator scope={SCOPE} download={download as never} synchronize={synchronize as never} /></Profiler>);
      await pass(0);
      expect(rendered).toHaveBeenCalled();
      prune.mockClear(); rendered.mockClear();
      await pass(HOUR / 2);
      expect(prune).not.toHaveBeenCalled();
      expect(rendered).not.toHaveBeenCalled();
    });
  });
  it("shows a refused check-in until the person has noted it (F4)", async () => {
    seed({ namesRemoved: true, conflicts: [{ operation_id: "left", outcome: "registration_changed" }] }, { registrations: [] });
    await mount();
    expect(screen.getByRole("alert")).toHaveTextContent("1 synchronization conflict");
    fireEvent.click(screen.getByRole("button", { name: "I have noted these" }));
    expect(await screen.findByText("No attendee list for this event is stored on this device.")).toBeVisible();
    expect(store.has(SCOPE)).toBe(false);
  });
  it("does not store a roster that arrives after the station was locked (F8)", async () => {
    let arrive!: (value: OfflineRoster) => void;
    download.mockReturnValueOnce(new Promise<OfflineRoster>(resolve => { arrive = resolve; }));
    const view = await mount();
    fireEvent.click(screen.getByRole("button", { name: "Download roster" }));
    await waitFor(() => expect(download).toHaveBeenCalled());
    view.unmount();
    await act(async () => { arrive(roster()); await Promise.resolve(); });
    expect(store.size).toBe(0);
  });
  it("does not store a roster that arrives after the person signed out (F8)", async () => {
    let arrive!: (value: OfflineRoster) => void;
    download.mockReturnValueOnce(new Promise<OfflineRoster>(resolve => { arrive = resolve; }));
    setAccessToken(`x.${btoa(JSON.stringify({ user_id: 5 }))}.y`);
    await mount({ scope: "staff:9" });
    fireEvent.click(screen.getByRole("button", { name: "Download roster" }));
    await waitFor(() => expect(download).toHaveBeenCalled());
    await clearAccessToken();
    await act(async () => { arrive(roster()); await Promise.resolve(); });
    expect(store.size).toBe(0);
  });
});

it("shows the station's own words instead of the server's, also in the kept record (journeys-leads-2 L2)", async () => {
  seed({ operations: [{ operation_id: "a", checkin_token: "TOKEN-ONE", reported_occurred_at: "2026-11-01T10:00:00Z" }] });
  synchronize.mockRejectedValue(new StructuredApiError(403, { code: "permission_denied", detail: "Invalid station session." }));
  await mount({ explain: (_cause, step) => `plain words for ${step}` });
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Synchronize" })); });
  expect(await screen.findByRole("alert")).toHaveTextContent("plain words for send");
  expect(screen.getByText("The server refused the last attempt: plain words for send")).toBeInTheDocument();
  expect(screen.queryByText(/Invalid station session/)).toBeNull();
});

describe("a clean-up that fails is said, and hides nothing (screens-01b-r4 F1)", () => {
  const op: QueuedCheckIn = { operation_id: "left", checkin_token: "TOKEN-ONE", reported_occurred_at: "2026-11-01T10:00:00Z" };
  const NAMES = /^Attendee names from offline check-in are still on this device/;
  const NOTHING = "No attendee list for this event is stored on this device.";

  it("still shows the unsent check-in with Synchronize when names could not be removed", async () => {
    fails.prune = true;
    seed({ operations: [op] }, { expires_at: "2026-11-02T00:00:00Z" });
    await mount();
    expect(await screen.findByText(NAMES)).toBeVisible();
    expect(screen.getByText("1 record on this device has not been sent yet.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Synchronize" })).toBeEnabled();
  });
  it("never says that nothing is stored while another event's names are still here", async () => {
    fails.prune = true;
    await mount();
    expect(await screen.findByText(NAMES)).toBeVisible();
    expect(screen.queryByText(NOTHING)).toBeNull();
  });
  it("says so with offline check-in switched off too, and offers no scanning", async () => {
    fails.remove = true;
    seed();
    await mount({ switchedOff: true });
    expect(await screen.findByText(NAMES)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Scan offline" })).toBeNull();
    expect(screen.queryByText(NOTHING)).toBeNull();
  });
  it("says that the stored check-ins could not be read, not that there are none", async () => {
    fails.load = true;
    await mount({ autoDownload: true });
    expect(await screen.findByText("The check-ins stored on this device could not be read. Reload the page to try again.")).toBeVisible();
    expect(screen.queryByText(NOTHING)).toBeNull();
    expect(download).not.toHaveBeenCalled();
  });
});
