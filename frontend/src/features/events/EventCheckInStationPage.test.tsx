import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api/errors";
import { EventCheckInStationPage } from "./EventCheckInStationPage";
import { endStationSession, resumeStationSession, startStationSession } from "../staff/eventCheckInOfflineApi";
import { loadOfflineState, wipeOfflineState, type OfflineCheckInState } from "../staff/eventCheckInOfflineStore";

vi.mock("../staff/eventCheckInOfflineApi", () => ({ startStationSession: vi.fn(), resumeStationSession: vi.fn(), endStationSession: vi.fn(), downloadStationRoster: vi.fn(), syncStationRoster: vi.fn() }));
vi.mock("../staff/eventCheckInOfflineStore", () => ({ loadOfflineState: vi.fn(), wipeOfflineState: vi.fn() }));
vi.mock("../staff/OfflineCheckInOperator", () => ({ OfflineCheckInOperator: () => <p>Offline operator ready</p> }));
beforeEach(() => {
  vi.clearAllMocks();
  sessionStorage.clear();
  vi.mocked(resumeStationSession).mockRejectedValue(new StructuredApiError(403, { code: "permission_denied" }));
  vi.mocked(startStationSession).mockResolvedValue(undefined);
  vi.mocked(wipeOfflineState).mockResolvedValue(undefined);
  vi.mocked(endStationSession).mockResolvedValue(undefined);
});
function mount() {
  return render(<MemoryRouter initialEntries={["/event-check-in/token"]}><Routes><Route path="/event-check-in/:stationToken" element={<EventCheckInStationPage />} /></Routes></MemoryRouter>);
}
async function submitPin() {
  mount();
  await waitFor(() => expect(screen.getByRole("button", { name: "Unlock station" })).toBeVisible());
  fireEvent.change(screen.getByLabelText("Station PIN"), { target: { value: "12345678" } });
  fireEvent.click(screen.getByRole("button", { name: "Unlock station" }));
}
async function unlock() {
  await submitPin();
  await screen.findByText("Offline operator ready");
  expect(startStationSession).toHaveBeenCalledWith("token", "12345678");
}
it.each([
  [new TypeError("Failed to fetch"), "Can't reach the server. Check the connection and try again."],
  [new StructuredApiError(429, { code: "throttled" }), "Too many attempts. Wait a minute and try again."],
  [new StructuredApiError(423, { code: "tenant_migration_quiesced", detail: "Station writes are paused." }), "Station writes are paused."],
  [new StructuredApiError(403, { code: "permission_denied", detail: "Invalid station request." }), /^That PIN did not unlock this station\. Check it with an organiser\./],
  [new StructuredApiError(403, { code: "event_closed", detail: "Check-in for this event is over." }), "Check-in for this event is over."],
  [new StructuredApiError(503, { code: "storage_unavailable" }), "The station is temporarily unavailable. Try again in a moment."],
])("explains an unlock failure %s", async (failure, message) => {
  vi.mocked(startStationSession).mockRejectedValueOnce(failure);
  await submitPin();
  expect(await screen.findByText(message)).toBeVisible();
  expect(screen.queryByText("Offline operator ready")).toBeNull();
});

it("keeps unsynced check-ins until explicit discard, then destroys local data before ending the session", async () => {
  vi.mocked(loadOfflineState).mockResolvedValue({ operations: [{ operation_id: "queued" }] } as unknown as OfflineCheckInState);
  await unlock();
  fireEvent.click(screen.getByRole("button", { name: "Lock station" }));
  await screen.findByRole("dialog", { name: "Discard check-ins and lock?" });
  expect(screen.getByText("1 unsynced check-in will be permanently removed from this device before it reaches the server.")).toBeVisible();
  expect(wipeOfflineState).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Keep working" }));
  expect(screen.getByText("Offline operator ready")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Lock station" }));
  fireEvent.click(await screen.findByRole("button", { name: "Discard and lock" }));
  await waitFor(() => expect(endStationSession).toHaveBeenCalledWith("token"));
  expect(wipeOfflineState).toHaveBeenCalledWith("station:token");
  expect(vi.mocked(wipeOfflineState).mock.invocationCallOrder[0]).toBeLessThan(vi.mocked(endStationSession).mock.invocationCallOrder[0]);
  expect(screen.getByLabelText("Station PIN")).toBeVisible();
});
it("shows the plural discard consequence for two queued check-ins", async () => {
  vi.mocked(loadOfflineState).mockResolvedValue({ operations: [{ operation_id: "first" }, { operation_id: "second" }] } as unknown as OfflineCheckInState);
  await unlock();
  fireEvent.click(screen.getByRole("button", { name: "Lock station" }));
  expect(await screen.findByText("2 unsynced check-ins will be permanently removed from this device before they reach the server.")).toBeVisible();
  expect(wipeOfflineState).not.toHaveBeenCalled();
});
it("keeps the station open if its local queue cannot be read", async () => {
  vi.mocked(loadOfflineState).mockRejectedValue(new Error("Storage unavailable"));
  await unlock();
  fireEvent.click(screen.getByRole("button", { name: "Lock station" }));
  await screen.findByText("Couldn't read local check-ins. Keep this station open and try again.");
  expect(wipeOfflineState).not.toHaveBeenCalled();
  expect(endStationSession).not.toHaveBeenCalled();
});

it("requires a confirmed session revocation before allowing another unlock", async () => {
  vi.mocked(loadOfflineState).mockResolvedValue(null);
  vi.mocked(endStationSession).mockRejectedValueOnce(new TypeError("Connection lost"));
  await unlock();
  fireEvent.click(screen.getByRole("button", { name: "Lock station" }));
  expect(await screen.findByText("The server did not confirm the station lock. Retry to end this session.")).toBeVisible();
  expect(screen.getByRole("button", { name: "Unlock station" })).toBeDisabled();
  expect(screen.queryByText("Offline operator ready")).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Retry station lock" }));
  await waitFor(() => expect(screen.queryByRole("button", { name: "Retry station lock" })).not.toBeInTheDocument());
  expect(endStationSession).toHaveBeenCalledTimes(2);
  expect(wipeOfflineState).toHaveBeenCalledTimes(1);
});

it("resumes a valid browser session on a fresh mount without asking for the PIN", async () => {
  vi.mocked(resumeStationSession).mockResolvedValue(undefined);
  const first = mount();
  expect(await screen.findByText("Offline operator ready")).toBeVisible();
  first.unmount();
  mount();
  expect(await screen.findByText("Offline operator ready")).toBeVisible();
  expect(resumeStationSession).toHaveBeenCalledTimes(2);
  expect(startStationSession).not.toHaveBeenCalled();
  expect(sessionStorage.length).toBe(0);
});

it("keeps a station locked after a reload during an unconfirmed revocation", async () => {
  sessionStorage.setItem("station:token:lock-pending", "1");
  mount();
  expect(screen.getByRole("button", { name: "Unlock station" })).toBeDisabled();
  expect(resumeStationSession).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Retry station lock" }));
  await waitFor(() => expect(sessionStorage.length).toBe(0));
  expect(endStationSession).toHaveBeenCalledWith("token");
});
