import { render, screen } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
import { beforeEach, expect, it, vi } from "vitest";
import { AppRoutes } from "./AppRoutes";

const { tenant } = vi.hoisted(() => ({ tenant: vi.fn() }));
vi.mock("./lib/tenant", () => ({ useTenant: tenant, useOptionalTenant: tenant }));
vi.mock("./features/NotFoundPage", () => ({ NotFoundPage: () => <h1>Page unavailable</h1> }));
vi.mock("./features/staff/StaffApp", () => ({ StaffApp: () => <h1>Staff {useLocation().pathname}{useLocation().search}</h1> }));
vi.mock("./features/inventory/PublicItemPage", () => ({ PublicItemPage: () => <h1>Item {useLocation().pathname}</h1> }));
vi.mock("./features/auth/MfaAccountPage", () => ({ MfaAccountPage: () => <h1>Two-step sign-in</h1> }));

beforeEach(() => tenant.mockReturnValue({ mode: "single", slug: "lab", loading: false, bootstrap: null }));
const open = (path: string) => render(<MemoryRouter initialEntries={[path]}><AppRoutes mode="single" landing={null} /></MemoryRouter>);

it.each([["/m/lab/items/7", "Item /items/7"], ["/m/lab/admin/inventory", "Staff /admin/inventory"],
  ["/m/lab/admin/inventory?item=9", "Staff /admin/inventory?item=9"]])("screens-06 F2: %s opens on the space's own site", async (path, heading) => {
  open(path);
  expect(await screen.findByRole("heading", { name: heading })).toBeInTheDocument();
});
it("a doubled slash after the prefix stays on this site", async () => {
  open("/m/lab//admin/inventory");
  expect(await screen.findByRole("heading", { name: "Staff /admin/inventory" })).toBeInTheDocument();
});
it("another space's prefix stays a not-found page", async () => {
  open("/m/other/admin/inventory");
  expect(await screen.findByRole("heading", { name: "Page unavailable" })).toBeInTheDocument();
});

it("screens-06 S7: a trailing slash opens the same page", async () => {
  open("/mfa/");
  expect(await screen.findByRole("heading", { name: "Two-step sign-in" })).toBeInTheDocument();
});

// Each entry prints the address, or checks single-space mode itself.
const ALLOWED = ["membershipLifecycle/InviteLinksManager.tsx", "MakerspaceDirectoryVisibility.tsx", "MakerspaceSettingsPanel.tsx", "panels/MachinesPanel.tsx", "platformSpaces/HostingRequestDrawer.tsx",
  "platformSpaces/SpaceDetailDrawer.tsx", "StaffApp.tsx", "StaffShell.tsx", "staffTabs.ts"];
it("staff screens build addresses with useTenantPath or staffTabPath, never by hand", () => {
  const root = join(process.cwd(), "src/features/staff");
  const files = (readdirSync(root, { recursive: true }) as string[]).filter(file => /\.tsx?$/.test(file) && !/\.test\./.test(file));
  const byHand = files.filter(file => /\/m\/\$\{/.test(readFileSync(join(root, file), "utf8"))).map(file => relative(root, join(root, file)).replace(/\\/g, "/"));
  expect(byHand.filter(file => !ALLOWED.includes(file))).toEqual([]);
});
