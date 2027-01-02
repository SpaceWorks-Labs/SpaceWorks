import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { PublicStatsSettingsPanel } from "./PublicStatsSettingsPanel";
import { publicStatsSettingsKey, type PublicStatsSettingsResponse } from "./api";

vi.mock("../../../lib/tenant", () => ({ useTenantPath: () => (part: string) => "/" + part }));
const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...await original<typeof import("../../../lib/api")>(), staffRequest }));
const data: PublicStatsSettingsResponse = {
  settings: { enabled: true, sections: ["lending"], period: "month", headline: [], tv_mode_enabled: true, tv_refresh_seconds: 60 },
  can_edit: true,
  choices: { sections: [{ key: "lending", label: "Inventory" }], periods: [{ key: "month", label: "This month" }],
    metrics: [], widgets: [{ key: "lending.tools_out", label: "Tools out", section: "lending", owner_module: "inventory", kind: "list" }],
    tv_refresh_min: 30, tv_refresh_max: 600, max_headline: 4 },
};

it("routes single-tenant previews and keeps unsaved visibility while fresh lock state arrives", async () => {
  staffRequest.mockResolvedValue(data);
  const client = new QueryClient();
  render(<QueryClientProvider client={client}><MemoryRouter><PublicStatsSettingsPanel makerspaceId={7} slug="lab" /></MemoryRouter></QueryClientProvider>);
  const widget = await screen.findByRole("checkbox", { name: "Tools out" });
  expect(screen.getByRole("link", { name: "Preview the stats page" })).toHaveAttribute("href", "/stats");
  expect(screen.getByRole("link", { name: "Preview TV mode" })).toHaveAttribute("href", "/stats/tv");
  fireEvent.click(widget);
  act(() => {
    client.setQueryData(publicStatsSettingsKey(7), { ...data, capabilities: {
      settings: {}, visibility: { "lending.tools_out": { editable: true, locked: true } },
    } });
  });
  expect(await screen.findByText("Locked for delegated managers. You can override this lock.")).toBeVisible();
  expect(widget).not.toBeChecked();
  expect(screen.getByRole("button", { name: "Save public stats" })).toBeEnabled();
});
