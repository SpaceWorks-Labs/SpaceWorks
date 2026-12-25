import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api/errors";
import { IGNORE_ANNOUNCER } from "../../test/announcer";
import { installMemoryIndexedDb } from "../../test/memoryIndexedDb";
import { downloadStationRoster, resumeStationSession, startStationSession, syncStationRoster, type OfflineRoster } from "../staff/eventCheckInOfflineApi";
import { loadOfflineState, queueBadgeReceipt, queueOfflineCheckIn, saveOfflineRoster } from "../staff/eventCheckInOfflineStore";
import { EventCheckInStationPage } from "./EventCheckInStationPage";

// The page, the check-in panel and the encrypted store are real; only the server is not (journeys-leads-2-r3 F5).
vi.mock("../staff/eventCheckInOfflineApi", () => ({ startStationSession: vi.fn(), resumeStationSession: vi.fn(), endStationSession: vi.fn(),
  downloadStationRoster: vi.fn(), syncStationRoster: vi.fn(), fetchStationBadge: vi.fn() }));

const SCOPE = "station:token";
const refused = new StructuredApiError(403, { code: "permission_denied", detail: "Invalid station request." });
const person = (registration_id: number, name: string) => ({ registration_id, name, checkin_token: `CODE-${registration_id}`, host_waiver_state: "on_file" as const });
const roster: OfflineRoster = {
  lease_token: "old", lease_id: "lease", server_time: "2026-10-10T00:00:00Z", issued_at: "2026-10-10T00:00:00Z", expires_at: "2999-01-01T00:00:00Z",
  scan_opens_at: "2026-10-10T00:00:00Z", scan_closes_at: "2999-01-01T00:00:00Z", sync_deadline: "2999-01-01T00:00:00Z",
  event: { id: 1, title: "Fest", starts_at: "2026-10-10T00:00:00Z", ends_at: "2999-01-01T00:00:00Z" },
  registrations: [person(1, "Asha Rao"), person(2, "Bo Lee"), person(3, "Cleo Unrelated")],
};
const op = (operation_id: string, checkin_token: string) => ({ operation_id, checkin_token, reported_occurred_at: "2026-10-10T01:00:00Z" });
const stored = async () => JSON.stringify(await loadOfflineState(SCOPE));

beforeEach(async () => {
  vi.resetAllMocks();
  installMemoryIndexedDb();
  // It replaces the whole navigator; without this the page rightly believes that the station is offline.
  Object.assign(navigator, { onLine: true });
  sessionStorage.clear();
  vi.mocked(startStationSession).mockResolvedValue(undefined);
  vi.mocked(resumeStationSession).mockResolvedValueOnce(undefined).mockRejectedValue(refused);
  vi.mocked(syncStationRoster).mockRejectedValue(refused);
  await saveOfflineRoster(SCOPE, roster);
  await queueOfflineCheckIn(SCOPE, op("a", "CODE-1"));
  await queueOfflineCheckIn(SCOPE, op("b", "CODE-2"));
});
afterEach(() => { vi.unstubAllGlobals(); });

async function enterPin() {
  // The field takes a PIN only once the page has asked whether an earlier session still holds.
  await screen.findByRole("button", { name: "Unlock station" });
  fireEvent.change(screen.getByLabelText("Station PIN"), { target: { value: "12345678" } });
  const unlock = screen.getByRole("button", { name: "Unlock station" });
  await waitFor(() => expect(unlock).toBeEnabled());
  fireEvent.click(unlock);
}

async function signedOutThenPin() {
  render(<MemoryRouter initialEntries={["/event-check-in/token"]}><Routes><Route path="/event-check-in/:stationToken" element={<EventCheckInStationPage />} /></Routes></MemoryRouter>);
  const send = await screen.findByRole("button", { name: "Synchronize" });
  await waitFor(() => expect(send).toBeEnabled());
  fireEvent.click(send);
  await screen.findByLabelText("Station PIN");
  // Nobody has proved the PIN yet: the reason is said, and no name.
  expect(screen.getByText(/2 check-ins on this device were not sent/)).toBeVisible();
  expect(screen.queryByText("Asha Rao")).toBeNull();
  await enterPin();
  await screen.findByText("2 records from before the PIN was entered again can no longer be sent.", { ignore: IGNORE_ANNOUNCER });
}

it("names the guests to check in again after a new PIN, stores nobody else, and staff tick them off", async () => {
  vi.mocked(downloadStationRoster).mockRejectedValue(new TypeError("Failed to fetch"));
  await signedOutThenPin();
  expect(screen.getByText("Asha Rao")).toBeVisible();
  expect(screen.getByText("Bo Lee")).toBeVisible();
  expect(await stored()).toContain("Asha Rao");
  expect(await stored()).not.toContain("Cleo Unrelated");

  fireEvent.click(screen.getByRole("button", { name: /^Tick off Asha Rao, / }));
  const heading = await screen.findByText("1 record from before the PIN was entered again can no longer be sent.", { ignore: IGNORE_ANNOUNCER });
  await waitFor(() => expect(heading).toHaveFocus());
  expect(await stored()).not.toContain("Asha Rao");
  expect(await stored()).toContain("Bo Lee");

  fireEvent.click(screen.getByRole("button", { name: /^Tick off Bo Lee, / }));
  await waitFor(() => expect(screen.queryByText(/before the PIN was entered again/)).toBeNull());
  // The list is gone with its heading; the keyboard stays in the panel (journeys-leads-2-r4 F2).
  await waitFor(() => expect(screen.getByRole("heading", { name: "Offline-ready check-in" })).toHaveFocus());
  expect(await loadOfflineState(SCOPE)).toBeNull();
});

it("names the guests to check in again also when the new list leaves one out, until staff tick them off", async () => {
  // The server's list holds only who is not checked in yet: Asha's first check-in had arrived, only its answer was lost.
  vi.mocked(downloadStationRoster).mockResolvedValue({ ...roster, lease_token: "new", lease_id: "next", registrations: roster.registrations.slice(1) });
  await queueBadgeReceipt(SCOPE, { operation_id: "print", registration_id: 2, method: "offline", printed_at: "2026-10-10T01:01:00Z" });
  vi.mocked(resumeStationSession).mockReset().mockRejectedValue(refused);
  render(<MemoryRouter initialEntries={["/event-check-in/token"]}><Routes><Route path="/event-check-in/:stationToken" element={<EventCheckInStationPage />} /></Routes></MemoryRouter>);
  await enterPin();
  await screen.findByText("3 records from before the PIN was entered again can no longer be sent.", { ignore: IGNORE_ANNOUNCER });
  expect(await screen.findByRole("button", { name: "Scan offline" })).toBeEnabled();
  expect(downloadStationRoster).toHaveBeenCalledTimes(1);
  const rows = screen.getAllByRole("listitem").filter(row => within(row).queryByRole("button", { name: /^Tick off/ }));
  expect(rows.map(row => row.textContent?.replace(/\d.*/, ""))).toEqual(["Asha RaoChecked in ", "Bo LeeChecked in ", "Bo LeeBadge printed "]);
  const sentence = "Not on the current list: already checked in, or cancelled.";
  expect(rows.map(row => within(row).queryByText(sentence) !== null)).toEqual([true, false, false]);
  expect(screen.queryByText("Cleo Unrelated")).toBeNull();
  expect((await loadOfflineState(SCOPE))?.lost).toHaveLength(3);

  // She is named, not scannable: her ticket queues nothing.
  fireEvent.click(screen.getByRole("button", { name: "Scan offline" }));
  fireEvent.change(await screen.findByLabelText("Find an offline check-in code"), { target: { value: "CODE-1" } });
  fireEvent.click(screen.getByRole("button", { name: "Find" }));
  expect(await screen.findByText("That is not a check-in code for this event.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Confirm attendance" })).toBeNull();
  expect((await loadOfflineState(SCOPE))?.operations).toEqual([]);
  // That scan downloaded the list once more; her name is still there, and goes with the tick-off.
  expect(downloadStationRoster).toHaveBeenCalledTimes(2);
  expect(await stored()).toContain("Asha Rao");
  fireEvent.click(screen.getByRole("button", { name: /^Tick off Asha Rao, / }));
  await screen.findByText("2 records from before the PIN was entered again can no longer be sent.", { ignore: IGNORE_ANNOUNCER });
  expect(await stored()).not.toContain("Asha Rao");
  expect(await stored()).toContain("Bo Lee");

  fireEvent.click(screen.getByRole("button", { name: "Lock station" }));
  expect(await screen.findByText("2 records of guests to check in again have not been ticked off yet.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Discard and lock" }));
  await waitFor(async () => expect(await loadOfflineState(SCOPE)).toBeNull());
});
