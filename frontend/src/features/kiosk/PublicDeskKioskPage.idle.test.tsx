import { act, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

// UIUX-AUDIT-1.0.0 (UX-A): the public desk is a shared screen. A member who signed in to borrow, or a
// visitor who typed their contact details, left that session and cart for the next person. After use,
// idle time now warns, then signs out and reloads the desk clean.
const api = vi.hoisted(() => ({ logout: vi.fn() }));
vi.mock("../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../lib/api")>("../../lib/api"), logout: api.logout }));
vi.mock("../../lib/tenant", async () => ({ ...await vi.importActual<typeof import("../../lib/tenant")>("../../lib/tenant"),
  useTenant: () => ({ mode: "single", slug: "lab", bootstrap: { makerspace: { name: "Lab" }, branding: {}, modules: [], features: [] } }),
  useTenantPath: () => (part = "") => `/${part}` }));
vi.mock("../inventory/PublicInventoryPage", () => ({ PublicInventoryPage: ({ embedded }: { embedded: (parts: { body: unknown; request: unknown }) => unknown }) =>
  embedded({ body: <p>Catalogue</p>, request: <p>Request panel</p> }) }));
vi.mock("../inventory/usePublicInventory", () => ({ useTenantBootstrap: () => ({ data: undefined }) }));
vi.mock("./useStationConnection", () => ({ useStationConnection: () => true }));

import { KIOSK_IDLE_RESET_MS } from "./kioskSession";
import { PublicDeskKioskPage } from "./PublicDeskKioskPage";

const reload = vi.fn();
beforeEach(() => {
  vi.useFakeTimers();
  api.logout.mockResolvedValue(undefined);
  Object.defineProperty(window, "location", { configurable: true, value: { ...window.location, reload } });
});
afterEach(() => { vi.useRealTimers(); reload.mockReset(); api.logout.mockReset(); sessionStorage.clear(); });

const show = () => render(<MemoryRouter><PublicDeskKioskPage slug="lab" /></MemoryRouter>);

it("does nothing while nobody has used the desk", async () => {
  show();
  await act(async () => { vi.advanceTimersByTime(KIOSK_IDLE_RESET_MS * 2); });
  expect(api.logout).not.toHaveBeenCalled();
  expect(reload).not.toHaveBeenCalled();
});

it("warns, then signs the last person out and reloads the desk after idle time", async () => {
  show();
  fireEvent.pointerDown(screen.getByText("Catalogue"));
  await act(async () => { vi.advanceTimersByTime(KIOSK_IDLE_RESET_MS - 5_000); });
  expect(screen.getByRole("button", { name: /Keep working/ })).toBeVisible();
  await act(async () => { vi.advanceTimersByTime(6_000); });
  expect(api.logout).toHaveBeenCalledWith("person");
  await act(async () => { for (let i = 0; i < 6; i += 1) await Promise.resolve(); });
  expect(reload).toHaveBeenCalled();
});

it("keeps the session when the person chooses Keep working", async () => {
  show();
  fireEvent.pointerDown(screen.getByText("Catalogue"));
  await act(async () => { vi.advanceTimersByTime(KIOSK_IDLE_RESET_MS - 5_000); });
  fireEvent.click(screen.getByRole("button", { name: /Keep working/ }));
  await act(async () => { vi.advanceTimersByTime(6_000); });
  expect(api.logout).not.toHaveBeenCalled();
});
