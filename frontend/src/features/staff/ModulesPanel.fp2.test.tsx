import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { staffRequest } from "../../lib/api";
import { ModulesPanel } from "./ModulesPanel";

vi.mock("../../lib/api", async importOriginal => ({
  ...(await importOriginal<typeof import("../../lib/api")>()),
  staffRequest: vi.fn(),
}));

const request = vi.mocked(staffRequest);
const module = { key: "machines", label: "Machines", description: "Manage machines.",
  installed: true, core: false, available: true, requires: [], pulls_in: [], required_by: [], workflows: [] };
const action = "Open this space's capability purge";

function show(superadmin: boolean) {
  request.mockImplementation(async path => {
    if (path.endsWith("/modules")) return {
      groups: [{ key: "machines", label: "Machines", description: "", modules: [module],
        installed_count: 1, module_count: 1 }],
      deployment: superadmin ? { apps: [], env_line: "TOMBSTONED_APPS=", requires_restart: true } : null,
      capability_purge_url: superadmin ? "/control/old-purge" : null,
    } as never;
    if (path.endsWith("/roles")) return [] as never;
    if (path.endsWith("/capability-purge")) return [{
      key: "machines.tobuy", summary: "Machine consumables to buy", switched_on: false, counts: { to_buy_items: 3 },
    }] as never;
    return { id: 7, name: "North Lab", enabled_features: [] } as never;
  });
  const query = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={query}><ModulesPanel makerspaceId={7} /></QueryClientProvider>);
}

describe("capability purge from Areas & add-ons", () => {
  beforeEach(() => { request.mockReset(); });

  it("opens the existing preview for the selected space", async () => {
    show(true);
    fireEvent.click(await screen.findByRole("button", { name: action }));
    const drawer = await screen.findByRole("dialog", { name: "Feature data of North Lab" });
    expect(await within(drawer).findByText(/Machine consumables to buy/)).toBeVisible();
    expect(request).toHaveBeenCalledWith("/admin/platform/spaces/7/capability-purge", {}, "platform");
    expect(screen.queryByRole("link", { name: action })).toBeNull();
  });

  it("keeps the purge control hidden for space staff and describes reinstalling", async () => {
    show(false);
    expect(await screen.findByText(/you may need to turn its sub-settings back on/)).toBeVisible();
    expect(screen.queryByRole("button", { name: action })).toBeNull();
    expect(screen.queryByRole("link", { name: action })).toBeNull();
    expect(request.mock.calls.some(([path]) => path.endsWith("/capability-purge"))).toBe(false);
  });
});
