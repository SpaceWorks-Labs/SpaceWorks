import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../lib/api/errors";
import { MakerspaceEmailSettings } from "./MakerspaceEmailSettings";
import { NotificationTimingSettings } from "./NotificationTimingSettings";
import type { Makerspace } from "./panels/shared";
import { PlatformDashboardPanel } from "./PlatformDashboardPanel";
import { SecuritySettingsPanel } from "./SecuritySettingsPanel";
import { TenantMigrationPairings } from "./TenantMigrationPairings";
import { WebsiteEmbedOrigins } from "./WebsiteEmbedOrigins";

// screens-01b-r2 F8: fixes of screens-01b that nothing would have noticed if they were undone.
const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api/requests", async original => ({ ...await original<object>(), staffRequest }));
vi.mock("./SpaceEmailSender", () => ({ SpaceEmailSender: () => null }));
vi.mock("./platformConsole/KeyCopyReminder", () => ({ KeyCopyReminder: () => null }));
vi.mock("./PlatformAnalyticsPanels", () => ({ PlatformAnalyticsPanels: () => null }));
vi.mock("./platformConsole/PlatformQueuesTable", () => ({ PlatformQueuesTable: () => null }));
vi.mock("./platformConsole/PlatformSearch", () => ({ PlatformSearch: () => null }));

const makerspace = { id: 7, name: "Lab", slug: "lab", enabled_modules: ["email"], enabled_features: [] } as unknown as Makerspace;
type Answer = (path: string, init?: RequestInit) => unknown;
const answer = (reply: Answer) => staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
  const value = reply(String(path), init);
  if (value instanceof Error) throw value;
  return value;
});
const show = (node: ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <MemoryRouter>{node}</MemoryRouter></QueryClientProvider>);

beforeEach(() => { staffRequest.mockReset(); });

it("a refused lock is no longer shown once another setting is changed (F20)", async () => {
  const setting = { key: "security.passkeys_allowed", label: "Allow passkeys", description: "", kind: "bool", default: true, choices: [], value: true, strict_value: false, lock: null };
  answer((path, init) => init?.method === "PUT" ? new StructuredApiError(409, { detail: "Someone else locked it." })
    : init?.method === "PATCH" ? new Promise(() => {})
    : path.endsWith("/security-settings") ? { makerspace_id: 7, settings: [setting], can_edit: true, can_lock: true, edited_as: "platform" } : {});
  show(<SecuritySettingsPanel makerspace={makerspace} />);
  fireEvent.click(await screen.findByRole("button", { name: "Lock off" }));
  expect(await screen.findByText("Someone else locked it.")).toBeVisible();
  fireEvent.click(screen.getByRole("checkbox", { name: /On/ }));
  await waitFor(() => expect(screen.queryByText("Someone else locked it.")).toBeNull());
});

it("a hidden pairing step reads and shows nothing, so no load error can stay hidden (F21)", async () => {
  answer(() => new StructuredApiError(500, { detail: "Identity unavailable." }));
  const view = show(<TenantMigrationPairings pairings={[]} active={false} />);
  await new Promise(resolve => setTimeout(resolve, 0));
  expect(staffRequest).not.toHaveBeenCalled();
  expect(view.container).toBeEmptyDOMElement();
});

it("a refused change of the notification recipients is announced (F21)", async () => {
  answer((path, init) => init?.method === "PATCH" ? new StructuredApiError(403, { detail: "Only a Space Manager can change this." })
    : path.endsWith("/notification-recipients") ? [{ id: 1, username: "ada", email: "ada@example.test", role: "space_manager", receives_notifications: true }]
    : path.includes("/units") ? { count: 0, scoped: false, results: [] } : {});
  show(<MakerspaceEmailSettings makerspace={makerspace} />);
  fireEvent.click(await screen.findByRole("checkbox", { name: /ada/ }));
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Only a Space Manager can change this.");
});

it("the checks stay on screen when the dashboard itself fails to load (F21)", async () => {
  answer(path => path.endsWith("/platform/dashboard") ? new StructuredApiError(503, { detail: "Busy." })
    : { checked_at: "2026-10-17T10:00:00Z", results: [{ key: "redis", makerspace_id: null, status: "error", message: "Redis is not reachable.", fix_url: "/admin/platform" }] });
  show(<PlatformDashboardPanel />);
  expect((await screen.findAllByText("Redis is not reachable.")).length).toBeGreaterThan(0);
  expect(await screen.findByText("Couldn't load the platform dashboard.")).toBeVisible();
  expect(screen.getByRole("button", { name: /Retry|Try again/ })).toBeVisible();
});

const timing = { quiet_start: "22:00", quiet_end: "07:00", digest_at: "08:00", channels: ["email", "telegram"], bounce_configured: false, daily_digest_default: false };

it("the delivery times stop saying saved after the next edit (F24)", async () => {
  answer((_path, init) => init?.method === "PATCH" ? { ...timing, ...JSON.parse(String(init.body)) } : timing);
  show(<NotificationTimingSettings makerspaceId={7} />);
  const quiet = await screen.findByLabelText("Quiet from");
  fireEvent.change(quiet, { target: { value: "21:00" } });
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  expect(await screen.findByText("Delivery policy saved.")).toBeVisible();
  fireEvent.change(quiet, { target: { value: "20:00" } });
  expect(screen.queryByText("Delivery policy saved.")).toBeNull();
});

it("the embed addresses stop saying saved after the next edit (F24)", async () => {
  let origins = ["https://partner.example"];
  answer((_path, init) => { if (init?.method === "PUT") origins = JSON.parse(String(init.body)).origins; return { origins }; });
  show(<WebsiteEmbedOrigins makerspaceId={7} />);
  const box = await screen.findByDisplayValue("https://partner.example");
  fireEvent.change(box, { target: { value: "https://other.example" } });
  fireEvent.click(screen.getByRole("button", { name: /^Save/ }));
  expect(await screen.findByText("Embed origins saved.")).toBeVisible();
  fireEvent.change(box, { target: { value: "https://third.example" } });
  expect(screen.queryByText("Embed origins saved.")).toBeNull();
});

it("offers only channels whose module is on, plus a saved one so it can be unticked (F35)", async () => {
  answer(() => timing);
  show(<NotificationTimingSettings makerspaceId={7} modules={["email"]} />);
  expect(await screen.findByRole("checkbox", { name: "Email" })).toBeChecked();
  expect(screen.queryByRole("checkbox", { name: "Slack" })).toBeNull();
  const telegram = screen.getByRole("checkbox", { name: "Telegram" });
  fireEvent.click(telegram);
  expect(telegram).not.toBeChecked();
});
