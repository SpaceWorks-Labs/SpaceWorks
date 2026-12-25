import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { ApiClientsTelegramSettings } from "../../features/staff/ApiClientsTelegramSettings";
import type { Machine } from "../../features/staff/machinesApi";
import { OverviewTab } from "../../features/staff/panels/machine/OverviewTab";
import type { Makerspace } from "../../features/staff/panels/shared";
import { PlatformConfigurationSection } from "../../features/staff/PlatformConfigurationSection";
import { WarrantySection } from "../../features/staff/WarrantySection";
import { hasUnsavedWork } from "../../lib/unsavedWork";
import { SettingsLayout } from "../layouts";

// leave-guard-r2 F2, over the real editors: a screen that was only read never asks.
const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), staffRequest }));
vi.mock("../../features/staff/panels/MachinePublicSettings", () => ({ MachinePublicSettings: () => null }));
const machine = { id: 4, name: "Laser A", location: "Bay 2", notes: "Old", firmware_version: "", camera_feed_url: "", status: "idle",
  usage_hours: "3", is_active: true, image_url: null, machine_type: { id: 7, name: "Laser cutters" } } as unknown as Machine;
const space = { id: 1, slug: "lab", name: "Lab" } as unknown as Makerspace;
const editors = [
  ["a machine's overview", <OverviewTab key="m" machine={machine} makerspaceId={1} canManageMachines canEdit canOperate canRetire={false} canUnretire={false} />, "Name"],
  ["a thing without a warranty yet", <WarrantySection key="w" hostKind="asset" hostId={9} />, "Vendor"],
  ["the Telegram settings", <ApiClientsTelegramSettings key="t" makerspace={space} />, "Telegram group chat ID"],
] as const;
let fail = false;
beforeEach(() => {
  fail = false;
  staffRequest.mockReset().mockImplementation(async (path: string, init?: RequestInit) => {
    if (init?.method && init.method !== "GET") { if (fail) throw new Error("Refused"); return {}; }
    if (path.includes("api-settings")) return { telegram_group_chat_id: "-100", telegram_bot_token_set: true };
    return /warrant/.test(path) ? null : { count: 0, results: [], components: [] };
  });
});
it.each(editors)("%s asks nothing untouched, asks once typed, and nothing after a failed save and Discard", async (_name, editor, label) => {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>{editor}</QueryClientProvider>);
  const field = await screen.findByRole("textbox", { name: label });
  await waitFor(() => expect(field).toBeEnabled());
  await new Promise(done => setTimeout(done, 30));
  const loaded = (field as HTMLInputElement).value;
  expect(hasUnsavedWork()).toBe(false);
  fireEvent.change(field, { target: { value: "typed" } });
  expect(hasUnsavedWork()).toBe(true);
  fail = true;
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  await screen.findByRole("alert");
  await waitFor(() => expect(screen.getByRole("button", { name: "Discard" })).toBeEnabled());
  expect(hasUnsavedWork()).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Discard" }));
  expect(field).toHaveValue(loaded);
  expect(hasUnsavedWork()).toBe(false);
});

it("the shared settings layouts do not guard a failed save with nothing typed", () => {
  const save = { onDiscard: vi.fn(), onSave: vi.fn(), error: "Refused" };
  const layout = (dirty: boolean) => <SettingsLayout header={{ title: "A", subtitle: "B" }} state={{ status: "ready" }} sections={[{ id: "x", title: "X", rows: <p>Row</p>, save: { ...save, dirty } }]} />;
  const view = render(layout(false));
  expect(screen.getByRole("button", { name: "Discard" })).toBeVisible();
  expect(hasUnsavedWork()).toBe(false);
  view.rerender(layout(true));
  expect(hasUnsavedWork()).toBe(true);
  view.unmount();
  render(<PlatformConfigurationSection title="A" subtitle="B" state={{ status: "ready" }} embedded save={{ ...save, dirty: false }}><p>Row</p></PlatformConfigurationSection>);
  expect(hasUnsavedWork()).toBe(false);
});
