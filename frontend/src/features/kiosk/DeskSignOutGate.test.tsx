import { act, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

// Screens-09-r2 F1, decision 2243: a sign-out that failed left the last person's cookie working, behind a clean screen.
// Only the network is faked here, so the sign-out, the refresh and the lock are the real ones.
vi.mock("../../lib/api/authFreeze", () => ({ freezeBeforeAuthMutation: async () => undefined, suspendPushForRefresh: async () => null,
  resumePushAfterRefresh: async () => undefined, queuePrivacyFreeze: () => undefined }));

import { logout, refreshAccessToken } from "../../lib/api";
import { getAccessToken, setAccessToken } from "../../lib/api/sessionTokens";
import { pendingDeskSignOut, releaseDeskSignOut } from "../../lib/api/deskSignOut";
import { DeskSignOutGate } from "./DeskSignOutGate";
import { KIOSK_IDLE_RESET_MS } from "./kioskSession";
import { PublicDeskIdleReset } from "./PublicDeskIdleReset";

const PENDING = "spaceworks.desk-sign-out";
const TOKEN = `h.${btoa(JSON.stringify({ user_id: 7 }))}.s`;
const real = window.location;
const replace = vi.fn(), reload = vi.fn();
let signOutAnswer: () => Promise<Response>;
const calls = (action: string) => vi.mocked(fetch).mock.calls.filter(([url]) => String(url).endsWith(`/auth/${action}`)).length;
const offline = () => Promise.reject(new TypeError("Failed to fetch"));
const answer = (status: number) => () => Promise.resolve(new Response(status === 204 ? null : "{}", { status }));
const settle = () => act(async () => { for (let i = 0; i < 30; i += 1) await Promise.resolve(); });
const wait = async (ms: number) => { act(() => { vi.advanceTimersByTime(ms); }); await settle(); };

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval", "Date"] });
  releaseDeskSignOut(); localStorage.clear(); sessionStorage.clear(); // a release writes the sign-out number
  vi.stubGlobal("fetch", vi.fn((url: string) => String(url).endsWith("/auth/logout") ? signOutAnswer()
    : Promise.resolve(new Response(JSON.stringify({ access: TOKEN }), { status: 200 }))));
  Object.defineProperty(window, "location", { configurable: true, value: { ...real, origin: real.origin, href: real.href, pathname: "/events", search: "", replace, reload } });
});
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); vi.clearAllMocks(); Object.defineProperty(window, "location", { configurable: true, value: real }); });

const show = (at = "/events") => render(<MemoryRouter initialEntries={[at]}><DeskSignOutGate><PublicDeskIdleReset /><p>Private page</p></DeskSignOutGate></MemoryRouter>);
async function idleAtDesk() {
  sessionStorage.setItem("spaceworks.public-desk", "/kiosk/lab");
  setAccessToken(TOKEN, "person");
  const view = show();
  await wait(KIOSK_IDLE_RESET_MS + 1_000);
  return view;
}

it.each([["the device is offline", offline], ["the server fails", answer(503)], ["the server refuses", answer(403)]])(
  "locks the screen and never signs the last person back in when %s", async (_case, failure) => {
  signOutAnswer = failure;
  await idleAtDesk();
  expect(screen.queryByText("Private page")).toBeNull();
  expect(screen.getByRole("alert")).toHaveTextContent(/stays locked/);
  expect(pendingDeskSignOut()).toBe("/kiosk/lab");
  expect(getAccessToken("person")).toBe("");
  expect(await refreshAccessToken("person")).toBe(false);
  expect(calls("refresh")).toBe(0);
  expect(replace).not.toHaveBeenCalled();
  // It repeats by itself, at once when the connection returns, and opens only on a confirmation.
  const before = calls("logout");
  await wait(16_000);
  expect(calls("logout")).toBeGreaterThan(before);
  expect(screen.queryByText("Private page")).toBeNull();
  signOutAnswer = answer(204);
  act(() => { window.dispatchEvent(new Event("online")); });
  await settle();
  expect(pendingDeskSignOut()).toBeNull();
  expect(replace).toHaveBeenCalledWith("/kiosk/lab");
  expect(screen.queryByText("Private page")).toBeNull(); // nothing flashes up before the reload
});

it("is still locked after a reload or a restart of the device", async () => {
  signOutAnswer = offline;
  (await idleAtDesk()).unmount();
  sessionStorage.clear(); // a restart also ends the tab
  show("/member");
  await settle();
  expect(screen.queryByText("Private page")).toBeNull();
  expect(await refreshAccessToken("person")).toBe(false);
  expect(calls("refresh")).toBe(0);
  signOutAnswer = answer(204);
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  await settle();
  expect(replace).toHaveBeenCalledWith("/kiosk/lab");
});

it("locks a second tab, drops the access it holds, and reloads it when the first tab got the confirmation", async () => {
  signOutAnswer = offline;
  setAccessToken(TOKEN, "person");
  show("/member");
  expect(screen.getByText("Private page")).toBeVisible();
  localStorage.setItem(PENDING, "/kiosk/lab");
  act(() => { window.dispatchEvent(new StorageEvent("storage", { key: PENDING, newValue: "/kiosk/lab" })); });
  await settle();
  expect(screen.queryByText("Private page")).toBeNull();
  expect(getAccessToken("person")).toBe("");
  localStorage.removeItem(PENDING);
  act(() => { window.dispatchEvent(new StorageEvent("storage", { key: PENDING, newValue: null })); });
  await settle();
  expect(replace).toHaveBeenCalledWith("/kiosk/lab");
});

it.each(["pageshow", "visibilitychange"])("hides a page the browser kept from before the sign-out, on %s (screens-09-r3 F1)", async event => {
  setAccessToken(TOKEN, "person");
  show("/member");
  expect(screen.getByText("Private page")).toBeVisible();
  // Another page of this tab, or another tab, signed the person out while this one was frozen: no storage event, no mark.
  localStorage.setItem("spaceworks.desk-signed-out", "41 /kiosk/lab");
  act(() => { if (event === "pageshow") window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true })); else document.dispatchEvent(new Event(event)); });
  expect(screen.queryByText("Private page")).toBeNull();
  await settle();
  expect(getAccessToken("person")).toBe("");
  expect(replace).toHaveBeenCalledWith("/kiosk/lab");
  expect(replace).toHaveBeenCalledTimes(1);
});

it("counts every confirmed sign-out at the desk, and none on a person's own device (screens-09-r3 F1)", async () => {
  const count = () => localStorage.getItem("spaceworks.desk-signed-out");
  signOutAnswer = answer(204);
  await logout("person");
  expect(count()).toBeNull();
  sessionStorage.setItem("spaceworks.public-desk", "/kiosk/lab");
  await logout("person");
  expect(count()).toBe("1 /kiosk/lab");
  await logout("person");
  expect(count()).toBe("2 /kiosk/lab");
});

it("ignores a refresh that was already on its way when the sign-out started", async () => {
  signOutAnswer = offline;
  let finish!: (value: Response) => void;
  vi.mocked(fetch).mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
  const refreshing = refreshAccessToken("person");
  await settle();
  localStorage.setItem(PENDING, "/kiosk/lab"); // marked by another tab
  finish(new Response(JSON.stringify({ access: TOKEN }), { status: 200 }));
  expect(await refreshing).toBe(false);
  expect(getAccessToken("person")).toBe("");
});

it("locks the desk too when a member's own Sign out fails there", async () => {
  signOutAnswer = offline;
  sessionStorage.setItem("spaceworks.public-desk", "/kiosk/lab");
  show("/member");
  await act(async () => { await logout("person").catch(() => undefined); });
  await settle();
  expect(screen.queryByText("Private page")).toBeNull();
});

it("leaves a staffed station usable: it has its own lock and may hold unsent handovers", async () => {
  signOutAnswer = offline;
  localStorage.setItem(PENDING, "/kiosk/lab");
  show("/kiosk/123e4567-e89b-42d3-a456-426614174000");
  await settle();
  expect(screen.getByText("Private page")).toBeVisible();
});

it("changes nothing on a person's own phone that goes offline", async () => {
  signOutAnswer = offline;
  setAccessToken(TOKEN, "person");
  show("/member");
  act(() => { window.dispatchEvent(new Event("offline")); });
  await wait(KIOSK_IDLE_RESET_MS * 2);
  expect(screen.getByText("Private page")).toBeVisible();
  expect(calls("logout")).toBe(0);
  act(() => { window.dispatchEvent(new Event("online")); });
  expect(await refreshAccessToken("person")).toBe(true);
  // Even their own failed sign-out sets no lock.
  await expect(logout("person")).rejects.toThrow();
  expect(pendingDeskSignOut()).toBeNull();
  expect(screen.getByText("Private page")).toBeVisible();
});
