import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiError } from "../../../lib/api/errors";
import { NotificationChannelPreferences } from "../NotificationChannelPreferences";

// Decisions 1121-1123: the channel-per-feature matrix saves each tick at once; a refusal puts the tick back and says why.
const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));

const rules = { catalog: [], mutes: [], channels: [{ key: "slack", label: "Slack" }],
  features: [{ key: "devices", label: "Devices", events: ["offline"] }],
  preferences: [{ feature: "devices", channel: "slack", enabled: false, source: "default" as const }] };
const settings = { slack_webhook_url_set: false, mattermost_webhook_url_set: false, discord_webhook_url_set: false, telegram_bot_token_set: false, telegram_group_chat_id: "" };
const key = ["notification-rules", 7] as const;
const never = () => new Promise(() => undefined);

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  client.setQueryData(key, rules);
  render(<QueryClientProvider client={client}><NotificationChannelPreferences makerspaceId={7} rules={rules} /></QueryClientProvider>);
  return client;
}
beforeEach(() => { staffRequest.mockReset(); });

describe("channel per feature (NotificationChannelPreferences)", () => {
  it("a refused tick is put back in the saved state and the server's sentence is shown", async () => {
    staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => { if (init?.method === "PATCH") throw apiError(403, { detail: "Only the Space Manager can change alert channels." }); return settings; });
    const client = show();
    fireEvent.click(screen.getByRole("checkbox", { name: "Slack for Devices" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Only the Space Manager can change alert channels.");
    await waitFor(() => expect(client.getQueryData<typeof rules>(key)?.preferences[0].enabled).toBe(false));
  });
  it("while a tick is saving every tick is off so it is sent once, and the tick shows as on straight away", async () => {
    staffRequest.mockImplementation((_path: string, init?: RequestInit) => init?.method === "PATCH" ? never() : Promise.resolve(settings));
    const client = show();
    fireEvent.click(screen.getByRole("checkbox", { name: "Slack for Devices" }));
    await waitFor(() => expect(client.getQueryData<typeof rules>(key)?.preferences[0].enabled).toBe(true));
    // screens-01b F26: blocked but not disabled, so the keyboard focus is not lost.
    const box = screen.getByRole("checkbox", { name: "Slack for Devices" });
    expect(box).toBeEnabled();
    expect(box).toHaveAttribute("aria-disabled", "true");
    fireEvent.click(box);
    expect(staffRequest.mock.calls.filter(([, init]) => init?.method === "PATCH")).toHaveLength(1);
  });
  it("a channel switched on without its webhook gets a setup warning in words, and a saved tick refreshes the matrix", async () => {
    const on = { ...rules, preferences: [{ ...rules.preferences[0], enabled: true }] };
    staffRequest.mockResolvedValue(settings);
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const spy = vi.spyOn(client, "invalidateQueries");
    render(<QueryClientProvider client={client}><NotificationChannelPreferences makerspaceId={7} rules={on} /></QueryClientProvider>);
    expect(await screen.findByText("Slack is enabled but its incoming webhook is not configured.")).toBeVisible();
    fireEvent.click(screen.getByRole("checkbox", { name: "Slack for Devices" }));
    await waitFor(() => expect(spy).toHaveBeenCalledWith({ queryKey: key }));
  });
});
