import { MemoryRouter } from "react-router-dom";
import { PlatformCredentialsPanel } from "../PlatformCredentialsPanel";
import { ChannelSetupPanel } from "../ChannelSetupPanel";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import type { ReactElement } from "react";
import { apiError } from "../../../lib/api/errors";

const { staffRequest, memberRequest, publicV1Request } = vi.hoisted(() => ({
  staffRequest: vi.fn(), memberRequest: vi.fn(), publicV1Request: vi.fn(),
}));
vi.mock("../../../lib/api", async original => ({ ...await original<object>(), staffRequest, memberRequest, publicV1Request }));
beforeEach(() => { staffRequest.mockReset(); memberRequest.mockReset(); publicV1Request.mockReset(); });

function mount(node: ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const view = render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
  return { client, invalidate, ...view };
}


const hidden = "saved-secret-should-never-render";
const replacement = "new-secret-for-in-flight-write";
const bot = {
  channel: "telegram", enabled: true, room_enabled: false, personal_enabled: true, provider: "telegram",
  email_fallback: true, integration_identity: "lab_bot", generation: 2, quotas: {},
  credentials_set: true, templates: [], credentials: { bot_token: hidden },
};
const list = (rows: unknown[]) => ({ count: rows.length, next: null, previous: null, results: rows });

it("keeps a leaked saved token out of the channel form and masks and clears its replacement", async () => {
  staffRequest.mockImplementation(async (path, init) => {
    if (path.endsWith("/channels/telegram") && init?.method === "PATCH") return bot;
    if (path.endsWith("/channels")) return list([bot]);
    return list([]);
  });
  const { container } = mount(<ChannelSetupPanel makerspaceId={5} enabledModules={["telegram"]} />);
  fireEvent.click(await screen.findByRole("button", { name: /^Telegram/ }));
  const token = screen.getByLabelText("Bot token");
  expect(token).toHaveAttribute("type", "password");
  expect(token).toHaveValue("");
  expect(container.innerHTML).not.toContain(hidden);
  fireEvent.change(token, { target: { value: replacement } });
  expect(token).toHaveValue(replacement);
  expect(token).toHaveAttribute("type", "password");
  fireEvent.click(screen.getByRole("button", { name: "Save Telegram" }));
  await waitFor(() => expect(token).toHaveValue(""));
  const writes = staffRequest.mock.calls.filter(([, init]) => init?.method === "PATCH");
  expect(writes).toHaveLength(1);
  expect(writes[0][0]).toBe("/integrations/makerspace/5/channels/telegram");
  expect(JSON.parse(writes[0][1].body).credentials).toEqual({ bot_token: replacement });
  expect(container.innerHTML).not.toContain(hidden);
});

it("shows own credential status without rendering a stored token and cancels a sender change", async () => {
  const config = { ...bot, channel: "sms", provider: "twilio", credentials: { auth_token: hidden } };
  staffRequest.mockImplementation(async path => {
    if (path.endsWith("/channels")) return list([config]);
    if (path.endsWith("/hosting-plan")) return { platform_switches: { sms: false }, resources: [], warnings: [], platform_resources: [] };
    throw new Error("Unexpected route");
  });
  const { container } = mount(<MemoryRouter><PlatformCredentialsPanel makerspaceId={5} enabledModules={["sms"]} walletOn={false} /></MemoryRouter>);
  expect(await screen.findByText("Own credentials set")).toBeVisible();
  expect(container.innerHTML).not.toContain(hidden);
  const toggle = screen.getByRole("switch");
  await waitFor(() => expect(toggle).toBeEnabled());
  fireEvent.click(toggle);
  const dialog = screen.getByRole("dialog", { name: "Change the sender?" });
  expect(within(dialog).getByText("Switching the platform sender for this channel reconnects it: people who connected their number for personal messages will need to connect again.")).toBeVisible();
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(staffRequest.mock.calls.filter(([, init]) => init?.method)).toEqual([]);
});

it.each([
  [403, "permission_denied", "Channel settings require a Space Manager.", "Channel settings require a Space Manager.", false],
  [404, "not_found", "Not found.", "This item doesn't exist or you can't access it.", false],
  [503, "unavailable", "Channel settings are unavailable.", "Channel settings are unavailable.", true],
] as const)("shows sender-switch refusal or outage %s %s without exposing credentials", async (status, code, detail, copy, retry) => {
  staffRequest.mockImplementation(async (path, init) => {
    if (init?.method === "PATCH") throw apiError(status, { code, detail });
    if (path.endsWith("/channels")) return list([{ ...bot, channel: "sms", provider: "twilio", personal_enabled: false }]);
    if (path.endsWith("/hosting-plan")) return { platform_switches: { sms: false }, resources: [], warnings: [], platform_resources: [] };
    throw new Error("Unexpected route");
  });
  const { client, invalidate, container } = mount(<MemoryRouter><PlatformCredentialsPanel makerspaceId={5} enabledModules={["sms"]} walletOn={false} /></MemoryRouter>);
  const toggle = await screen.findByRole("switch");
  await waitFor(() => expect(toggle).toBeEnabled());
  fireEvent.click(toggle);
  expect(await screen.findByText(copy)).toBeVisible();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status, code });
  expect(toggle).not.toBeChecked();
  expect(container.innerHTML).not.toContain(hidden);
  if (retry) expect(screen.getByRole("button", { name: "Retry" })).toBeEnabled();
  else expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(invalidate).not.toHaveBeenCalled();
  expect(staffRequest.mock.calls.filter(([, init]) => init?.method)).toEqual([
    ["/integrations/makerspace/5/channels/sms", { method: "PATCH", body: '{"use_platform_sender":true}' }],
  ]);
});
