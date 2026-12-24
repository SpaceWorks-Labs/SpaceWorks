import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { Link, MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

// Screens-09 F3: the desk page signed an idle person out, but Events, Shop and Member area, one tap away, never did.
const api = vi.hoisted(() => ({ logout: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), logout: api.logout }));
vi.mock("../../lib/tenant", async original => ({ ...await original<typeof import("../../lib/tenant")>(),
  useTenant: () => ({ mode: "single", slug: "lab", bootstrap: { makerspace: { name: "Lab" }, branding: {}, modules: [], features: [] } }),
  useTenantPath: () => (part = "") => `/${part}` }));
vi.mock("../inventory/PublicInventoryPage", () => ({ PublicInventoryPage: ({ embedded }: { embedded: (parts: { body: unknown; request: unknown }) => unknown }) =>
  embedded({ body: <Link to="/events">Go to events</Link>, request: null }) }));
vi.mock("../inventory/usePublicInventory", () => ({ useTenantBootstrap: () => ({ data: undefined }) }));
vi.mock("./useStationConnection", () => ({ useStationConnection: () => true }));

import { Modal } from "../../components/ui/Modal";
import { KIOSK_IDLE_RESET_MS } from "./kioskSession";
import { PublicDeskIdleReset } from "./PublicDeskIdleReset";
import { PublicDeskKioskPage } from "./PublicDeskKioskPage";

const replace = vi.fn();
const reload = vi.fn();
const real = window.location;
beforeEach(() => {
  vi.useFakeTimers(); sessionStorage.clear(); localStorage.clear(); api.logout.mockResolvedValue(undefined);
  Object.defineProperty(window, "location", { configurable: true, value: { ...real, pathname: "/events", replace, reload } });
});
afterEach(() => { vi.useRealTimers(); vi.clearAllMocks(); Object.defineProperty(window, "location", { configurable: true, value: real }); });

const show = (at: string) => render(<MemoryRouter initialEntries={[at]}><PublicDeskIdleReset /><Routes>
  <Route path="/kiosk/lab" element={<PublicDeskKioskPage slug="lab" />} />
  <Route path="*" element={<><p>Another page</p><Link to="/kiosk/lab">Desk</Link></>} />
</Routes></MemoryRouter>);
const wait = (ms: number) => act(async () => { vi.advanceTimersByTime(ms); for (let i = 0; i < 6; i += 1) await Promise.resolve(); });

it("signs out, clears what was left and returns to the desk from a page the desk links to", async () => {
  localStorage.setItem("spaceworks.shop.cart:lab", "[1]"); localStorage.setItem("makerspace.theme", "dark");
  show("/kiosk/lab");
  fireEvent.click(screen.getByText("Go to events"));
  await wait(KIOSK_IDLE_RESET_MS - 5_000);
  expect(screen.getByText("Signing out in 5 seconds.")).toBeVisible();
  await wait(6_000);
  expect(api.logout).toHaveBeenCalledWith("person");
  expect(replace).toHaveBeenCalledWith("/kiosk/lab");
  expect(localStorage.getItem("spaceworks.shop.cart:lab")).toBeNull();
  expect(localStorage.getItem("makerspace.theme")).toBe("dark");
  // A page that asks before leaving cannot hold the screen open.
  const asks = vi.fn(); window.addEventListener("beforeunload", asks);
  window.dispatchEvent(new Event("beforeunload"));
  window.removeEventListener("beforeunload", asks);
  expect(asks).not.toHaveBeenCalled();
});

it("keeps the person when they choose Keep working", async () => {
  show("/kiosk/lab");
  fireEvent.click(screen.getByText("Go to events"));
  await wait(KIOSK_IDLE_RESET_MS - 5_000);
  fireEvent.click(screen.getByRole("button", { name: /Keep working/ }));
  await wait(6_000);
  expect(api.logout).not.toHaveBeenCalled();
});

it("warns above an open dialog, takes the focus and gives it back (screens-09-r2 F3)", async () => {
  sessionStorage.setItem("spaceworks.public-desk", "/kiosk/lab");
  render(<MemoryRouter initialEntries={["/events"]}><PublicDeskIdleReset /><Modal open onClose={vi.fn()} title="Sign in"><input aria-label="Email" /></Modal></MemoryRouter>);
  const field = screen.getByRole("textbox", { name: "Email" });
  act(() => { field.focus(); });
  await wait(KIOSK_IDLE_RESET_MS - 30_000);
  const warning = screen.getByRole("alertdialog", { name: "Are you still there?" });
  expect(within(warning).getByText("Signing out in 30 seconds.")).toBeVisible();
  expect(warning).toHaveAccessibleDescription(/about to be signed out/);
  const keep = within(warning).getByRole("button", { name: "Keep working" });
  expect(keep).toHaveFocus();
  expect(keep.closest("[inert]")).toBeNull();
  expect(field.closest("[inert]")).not.toBeNull();
  expect(screen.queryByText(/station is about to lock/i)).toBeNull();
  fireEvent.click(keep);
  await wait(31_000);
  expect(api.logout).not.toHaveBeenCalled();
  expect(screen.queryByRole("alertdialog")).toBeNull();
  expect(field).toHaveFocus();
});

it("still counts as used after coming back to the desk page", async () => {
  sessionStorage.setItem("spaceworks.public-desk", "/kiosk/lab");
  show("/events");
  act(() => { screen.getByText("Desk").dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true })); });
  expect(screen.getByText("Go to events")).toBeVisible();
  await wait(KIOSK_IDLE_RESET_MS + 1_000);
  expect(api.logout).toHaveBeenCalledWith("person");
});

it.each(["/events", "/kiosk/123e4567-e89b-42d3-a456-426614174000"])("leaves %s alone in a tab that is not the desk, or on a staffed station", async path => {
  if (path.startsWith("/kiosk")) sessionStorage.setItem("spaceworks.public-desk", "/kiosk/lab");
  show(path);
  await wait(KIOSK_IDLE_RESET_MS * 2);
  expect(api.logout).not.toHaveBeenCalled();
});
