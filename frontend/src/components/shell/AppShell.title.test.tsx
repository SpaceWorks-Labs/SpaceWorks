import { act, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { Circle } from "lucide-react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { AppShell } from "./AppShell";
import { PageMetadata } from "../PageMetadata";
import { applyTenantBranding } from "../../lib/branding";
import type { AppShellProps } from "./types";

const user = { name: "Casey", menu: [] };
const item = (key: string, label: string) => ({ key, label, href: `/admin/${key}`, icon: Circle });
const props = (activeKey: string): AppShellProps => ({ variant: "staff", compactNav: "drawer", activeKey, user, children: <h1>Page</h1>,
  workspace: { name: "Fab Lab", subtitle: "", avatar: { kind: "avatar", name: "Fab Lab", seed: "fab" } },
  nav: [{ key: "desk", items: [item("requests", "Requests"), { ...item("settings", "Settings"), children: [item("roles", "Roles")] }],
    more: [item("reports", "Reports")] }] });
const shell = (activeKey: string, path = "/admin") => <MemoryRouter initialEntries={[path]}><AppShell {...props(activeKey)} /></MemoryRouter>;

beforeEach(() => { document.title = "Space Works"; });
afterEach(() => { vi.restoreAllMocks(); });

it("titles each staff screen with its nav label and the space, and restores the old title (UX-PRO A2/N1)", () => {
  const view = render(shell("requests"));
  expect(document.title).toBe("Requests · Fab Lab");
  view.rerender(shell("roles"));
  expect(document.title).toBe("Roles · Fab Lab");
  view.rerender(shell("reports"));
  expect(document.title).toBe("Reports · Fab Lab");
  view.unmount();
  expect(document.title).toBe("Space Works");
});

it("keeps tenant branding from overwriting the shell title", () => {
  render(shell("requests"));
  applyTenantBranding({ branding: { display_name: "Fab Lab" }, makerspace: { name: "Fab Lab" }, theme: {} } as unknown as Parameters<typeof applyTenantBranding>[0]);
  expect(document.title).toBe("Requests · Fab Lab");
});

it("leaves the title to a page that sets its own metadata", () => {
  render(<MemoryRouter><AppShell {...props("requests")}><PageMetadata title="Bosch drill · Fab Lab" description="An item" path="/items/1" /></AppShell></MemoryRouter>);
  expect(document.title).toBe("Bosch drill · Fab Lab");
});

it("says once, at shell level, that the device is offline, but not on screens with their own offline state (UX-PRO A7)", () => {
  vi.spyOn(navigator, "onLine", "get").mockReturnValue(true);
  const view = render(shell("requests"));
  expect(screen.queryByText("You are offline.")).toBeNull();
  vi.spyOn(navigator, "onLine", "get").mockReturnValue(false);
  act(() => { window.dispatchEvent(new Event("offline")); });
  expect(screen.getByText("You are offline.").closest("[aria-live]")).toHaveAttribute("aria-live", "polite");
  view.unmount();
  render(shell("requests", "/admin/scanner"));
  expect(screen.queryByText("You are offline.")).toBeNull();
});
