import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { NetworkError, StructuredApiError } from "../../../lib/api/errors";
import { DomainSettingsSection } from "../DomainSettingsSection";
import { domainSettingsKey, type DomainSettings } from "../domainSettingsApi";

const { request } = vi.hoisted(() => ({ request: vi.fn<(path: string, init?: RequestInit) => Promise<unknown>>() }));
vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest: request }));

const path = "/admin/makerspace/7/domain-settings/events";
const eventWebsite = { key: "events.website", label: "Event websites", description: "", parent_module: "events",
  requires_features: [], enabled: false, available: true, editable: true, locked: false };
const initial: DomainSettings = {
  domain: "events", editable: true, features: [eventWebsite],
  settings: { event_reminder_lead_hours: [24] },
  setting_permissions: { event_reminder_lead_hours: { editable: true, locked: false } },
};
const writes = () => request.mock.calls.filter(([, init]) => init?.method === "PATCH");
const hours = () => screen.getByRole("textbox", { name: "Event reminder lead hours" });
const website = () => screen.getByRole("checkbox", { name: /^Event websites/ });

beforeEach(() => { request.mockReset(); });

async function mount(write: () => Promise<DomainSettings>, snapshot = initial) {
  request.mockImplementation(async (url, init) => {
    if (url === path && init?.method === "PATCH") return write();
    if (url === path && !init?.method) return snapshot;
    if (url === "/admin/makerspace/7/settings-authority/effective" && !init?.method) return { modules: [] };
    throw new Error(`Unexpected request ${url}`);
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}><DomainSettingsSection makerspaceId={7} domain="events" /></QueryClientProvider>);
  await screen.findByRole("checkbox", { name: /^Event websites/ });
  return { client, invalidate };
}

it.each(["feature", "setting"])("blocks overlapping domain changes during a pending %s write and caches the response", async kind => {
  let finish!: (value: DomainSettings) => void;
  const pending = new Promise<DomainSettings>(resolve => { finish = resolve; });
  const { client, invalidate } = await mount(() => pending);
  fireEvent.change(hours(), { target: { value: "36, 2" } });
  const save = screen.getByRole("button", { name: "Save changes" });
  const form = save.closest("form");
  if (!form) throw new Error("Domain settings form is missing");
  const action = kind === "feature" ? website() : save;
  const patch = kind === "feature" ? { features: { "events.website": true } }
    : { settings: { event_reminder_lead_hours: [36, 2] } };
  fireEvent.click(action);
  await waitFor(() => expect(action).toBeDisabled());
  expect(hours()).toBeDisabled();
  expect(website()).toBeDisabled();
  await act(async () => {
    fireEvent.submit(form);
    fireEvent.click(website());
  });
  expect(writes()).toEqual([[path, { method: "PATCH", body: JSON.stringify(patch) }]]);
  expect(client.getQueryData(domainSettingsKey(7, "events"))).toEqual(initial);

  const response: DomainSettings = kind === "feature" ? { ...initial, features: [{ ...eventWebsite, enabled: true }] }
    : { ...initial, settings: { event_reminder_lead_hours: [36, 2] } };
  await act(async () => { finish(response); });
  expect(await screen.findByText(kind === "feature" ? "Features updated." : "Settings saved.")).toBeVisible();
  expect(client.getQueryData(domainSettingsKey(7, "events"))).toEqual(response);
  expect(invalidate.mock.calls).toEqual([
    [{ queryKey: ["makerspace-settings", 7] }], [{ queryKey: ["makerspaces"] }],
    [{ queryKey: ["staff", "makerspaces"] }], [{ queryKey: ["staff", "me"] }],
  ]);
  expect(writes()).toEqual([[path, { method: "PATCH", body: JSON.stringify(patch) }]]);
});

it("disables an unavailable module switch without attempting a write", async () => {
  await mount(async () => initial, { ...initial, features: [{ ...eventWebsite, available: false }] });
  expect(website()).toBeDisabled();
  expect(screen.getByText("Needs a module that is not installed here.")).toBeVisible();
  await act(async () => { fireEvent.click(website()); });
  expect(writes()).toEqual([]);
});

it("shows the missing feature prerequisite and keeps the previous domain settings", async () => {
  const copy = "events.embed requires events.website to be enabled.";
  const snapshot = { ...initial, features: [{ ...eventWebsite, enabled: true }, {
    ...eventWebsite, key: "events.embed", label: "Event embeds", requires_features: ["events.website"],
  }] };
  const { client, invalidate } = await mount(async () => { throw new StructuredApiError(400, { features: [copy] }); }, snapshot);
  const toggle = screen.getByRole("checkbox", { name: "Event embeds" });
  fireEvent.click(toggle);
  expect(await screen.findByText(copy)).toBeVisible();
  expect(toggle).not.toBeChecked();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 400, code: undefined });
  expect(client.getQueryData(domainSettingsKey(7, "events"))).toEqual(snapshot);
  expect(invalidate).not.toHaveBeenCalled();
  expect(writes()).toEqual([[path, { method: "PATCH", body: JSON.stringify({ features: { "events.embed": true } }) }]]);
});

it.each<[number, string, string, string]>([
  [403, "permission_denied", "You do not have permission to perform this action.", "You do not have permission to perform this action."],
  [403, "setting_locked", "The Space Manager has locked this setting.", "The Space Manager has locked this setting."],
  [403, "setting_not_delegated", "The Space Manager has not given you control of these settings.", "The Space Manager has not given you control of these settings."],
  [404, "not_found", "Not found.", "This item doesn't exist or you can't access it."],
  [429, "throttled", "Request was throttled.", "Request was throttled."],
])("keeps domain settings draft and cache on %s %s without Retry", async (status, code, detail, copy) => {
  const { client, invalidate } = await mount(async () => { throw new StructuredApiError(status, { code, detail }); });
  fireEvent.change(hours(), { target: { value: "36, 2" } });
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  expect(await screen.findByText(copy)).toBeVisible();
  expect(hours()).toHaveValue("36, 2");
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status, code });
  expect(client.getQueryData(domainSettingsKey(7, "events"))).toEqual(initial);
  expect(invalidate).not.toHaveBeenCalled();
  expect(writes()).toEqual([[path, { method: "PATCH", body: JSON.stringify({ settings: { event_reminder_lead_hours: [36, 2] } }) }]]);
});

it.each([
  { kind: "feature", outage: "server" }, { kind: "feature", outage: "network" },
  { kind: "setting", outage: "server" }, { kind: "setting", outage: "network" },
])("retries the original domain $kind patch after a $outage outage", async ({ kind, outage }) => {
  const error = outage === "server"
    ? new StructuredApiError(503, { code: "service_unavailable", detail: "Settings are temporarily unavailable." })
    : new NetworkError();
  const isFeature = kind === "feature";
  const response: DomainSettings = isFeature ? { ...initial, features: [{ ...eventWebsite, enabled: true }] }
    : { ...initial, settings: { event_reminder_lead_hours: [36, 2] } };
  const write = vi.fn<() => Promise<DomainSettings>>().mockRejectedValueOnce(error).mockResolvedValueOnce(response);
  const { client, invalidate } = await mount(write);
  if (!isFeature) fireEvent.change(hours(), { target: { value: "36, 2" } });
  const patch = isFeature ? { features: { "events.website": true } } : { settings: { event_reminder_lead_hours: [36, 2] } };
  const expected = [path, { method: "PATCH", body: JSON.stringify(patch) }];
  fireEvent.click(isFeature ? website() : screen.getByRole("button", { name: "Save changes" }));
  const retry = await screen.findByRole("button", { name: "Retry" });
  expect(screen.getByText(outage === "server"
    ? "Settings are temporarily unavailable." : "We couldn't reach the server. Check your connection, then try again.")).toBeVisible();
  expect(client.getMutationCache().getAll()[0].state.error).toBe(error);
  expect(writes()).toEqual([expected]);
  expect(invalidate).not.toHaveBeenCalled();
  if (!isFeature) fireEvent.change(hours(), { target: { value: "48" } });
  fireEvent.click(retry);
  expect(await screen.findByText(isFeature ? "Features updated." : "Settings saved.")).toBeVisible();
  expect(writes()).toEqual([expected, expected]);
  expect(client.getQueryData(domainSettingsKey(7, "events"))).toEqual(response);
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});

it.each([
  { group: "settings", key: "event_reminder_lead_hours", copy: "Use up to 100 unique whole lead hours from 1 to 8760; [] disables reminders." },
  { group: "features", key: "events.website", copy: "Not a events setting." },
])("puts a nested domain $group validation refusal on its field", async ({ group, key, copy }) => {
  const error = new StructuredApiError(400, { [group]: { [key]: [copy] } });
  const { client, invalidate } = await mount(async () => { throw error; });
  const field = group === "settings" ? hours() : website();
  const patch = group === "settings" ? { settings: { event_reminder_lead_hours: [36, 2] } } : { features: { "events.website": true } };
  if (group === "settings") fireEvent.change(field, { target: { value: "36, 2" } });
  fireEvent.click(group === "settings" ? screen.getByRole("button", { name: "Save changes" }) : field);
  expect(await screen.findByText(copy)).toBeVisible();
  expect(field).toHaveAttribute("aria-invalid", "true");
  expect(field).toHaveAccessibleDescription(copy);
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 400, code: undefined });
  expect(client.getQueryData(domainSettingsKey(7, "events"))).toEqual(initial);
  expect(invalidate).not.toHaveBeenCalled();
  expect(writes()).toEqual([[path, { method: "PATCH", body: JSON.stringify(patch) }]]);
});
