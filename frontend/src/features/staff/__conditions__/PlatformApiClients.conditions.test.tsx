import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactElement } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";
import { ApiClientsPanel } from "../ApiClientsPanel";
import { ApiClientsTelegramSettings } from "../ApiClientsTelegramSettings";
import type { Makerspace } from "../StaffPanels";

// UI-GAP-PLAT: API clients (create, request, revoke, scopes) and the Telegram settings of one space.
const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

const space = { id: 7, name: "Community Lab", public_code: "lab", slug: "lab", telegram_group_chat_id: "", frontend_domain: null,
  hidden_from_central_directory: false } as Makerspace;
const scope = { value: "public:read", label: "Public read", description: "Read.", group: "Public API", grantable: true, lock_reason: null, client_types: ["server"] };
const client = (over: object = {}) => ({ id: 9, label: "ERP", client_id: "ck_erp", client_type: "server", last_seen_at: null,
  allowed_origins: ["https://erp.example"], scopes: ["public:read"], is_active: true, created_at: "2026-08-20T00:00:00Z", ...over });
type Reply = (path: string, init?: RequestInit) => unknown;
function show(ui: ReactElement, reply: Reply) {
  api.staffRequest.mockImplementation((path: string, init?: RequestInit) => {
    const out = reply(path, init);
    return out instanceof Error ? Promise.reject(out) : Promise.resolve(out);
  });
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(qc, "invalidateQueries");
  render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
  return invalidate;
}
const readReply = (clients: object[], requests: object[]): Reply => path => {
  if (path.includes("api-client-scopes")) return { count: 1, next: null, previous: null, results: [scope] };
  if (path.includes("api-clients")) return { results: clients };
  if (path.includes("api-key-requests")) return { results: requests };
  return [];
};
const panel = (manage: boolean, clients: object[] = [], requests: object[] = [], mutate: Reply = () => client()) => show(
  <ApiClientsPanel makerspace={space} isSuperadmin={false} canManageMakerspace={manage} />,
  (path, init) => init?.method && init.method !== "GET" ? mutate(path, init) : readReply(clients, requests)(path));
const mutations = () => api.staffRequest.mock.calls.filter(call => call[1]?.method && call[1].method !== "GET");
const isField = (el: HTMLElement) => /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName);
const fieldNow = (name: string | RegExp) => screen.getAllByLabelText(name).find(isField)!;
const field = async (name: string | RegExp) => (await screen.findAllByLabelText(name)).find(isField)!;
beforeEach(() => { api.staffRequest.mockReset(); });

async function fillCreate() {
  const create = within((await screen.findByRole("heading", { name: "New API client" })).closest("section")!);
  fireEvent.change(create.getByLabelText("Client label"), { target: { value: "App" } });
  fireEvent.change(create.getByLabelText(/allowed browser origins/i), { target: { value: "https://app.example" } });
  fireEvent.click(await create.findByRole("checkbox", { name: /public read/i }));
  return create;
}

describe("API clients by client state and role", () => {
  it("an active client offers Revoke, which confirms first and says it can be reactivated", async () => {
    const invalidate = panel(true, [client()]);
    fireEvent.click(await screen.findByRole("button", { name: "Actions for ERP" }));
    fireEvent.click(screen.getByRole("menuitem", { name: /^Revoke/ }));
    expect(screen.getByText(/You can reactivate it later/)).toBeVisible();
    expect(mutations()).toHaveLength(0);
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Revoke" }));
    await waitFor(() => expect(mutations()).toHaveLength(1));
    expect(JSON.parse(mutations()[0][1].body)).toEqual({ is_active: false });
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["api-clients", 7] }));
  });
  it("an inactive client reads Inactive and offers Reactivate instead of Revoke", async () => {
    panel(true, [client({ is_active: false })]);
    expect(await screen.findByText("Inactive")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Actions for ERP" }));
    expect(screen.getByRole("menuitem", { name: "Reactivate" })).toBeVisible();
    expect(screen.queryByRole("menuitem", { name: /^Revoke/ })).toBeNull();
  });
  it("a peer client is marked as another space", async () => {
    panel(true, [client({ client_type: "peer" })]);
    expect(await screen.findByText("Another space")).toBeVisible();
  });
  it("a space manager sees the client list and the create form, not the access request form", async () => {
    panel(true, [client()]);
    expect(await screen.findByRole("heading", { name: "New API client" })).toBeVisible();
    expect(screen.queryByRole("button", { name: "Submit API access request" })).toBeNull();
  });
  it("staff without manage rights see only the request form and their own requests with the decision note", async () => {
    panel(false, [], [{ id: 1, label: "My tool", status: "rejected", resolution_note: "Use the staff API.", created_at: "2026-08-20T00:00:00Z" }]);
    expect(await screen.findByRole("button", { name: "Submit API access request" })).toBeVisible();
    expect(screen.queryByLabelText("Client label")).toBeNull();
    expect(await screen.findByText(/Use the staff API\./)).toBeVisible();
    expect(api.staffRequest.mock.calls.some(call => String(call[0]).includes("api-clients"))).toBe(false);
  });
  it("a refused request for access shows the server's sentence in an alert and keeps what was typed", async () => {
    panel(false, [], [], () => new StructuredApiError(403, { detail: "You may not ask for API access here.", code: "forbidden" }));
    fireEvent.change(await field("Request label"), { target: { value: "Tool" } });
    fireEvent.change(fieldNow("Reason for API access"), { target: { value: "Sync" } });
    fireEvent.change(fieldNow(/allowed browser origins/i), { target: { value: "https://t.example" } });
    fireEvent.click(screen.getByRole("button", { name: "Submit API access request" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("You may not ask for API access here.");
    expect(fieldNow("Request label")).toHaveValue("Tool");
  });
  it("a refused create shows the server's sentence in an alert and keeps the form", async () => {
    panel(true, [], [], () => new StructuredApiError(409, { detail: "This space already has the most API clients its plan allows.", code: "quota_exceeded" }));
    const create = await fillCreate();
    fireEvent.click(create.getByRole("button", { name: "Create API client" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This space already has the most API clients its plan allows.");
    expect(create.getByLabelText("Client label")).toHaveValue("App");
  });
  it("a second click on Create while the first is in flight sends one request", async () => {
    let finish: (value: unknown) => void = () => undefined;
    panel(true, [], []);
    api.staffRequest.mockImplementation((path: string, init?: RequestInit) =>
      init?.method === "POST" ? new Promise(resolve => { finish = resolve; }) : Promise.resolve(readReply([], [])(path)));
    const create = await fillCreate();
    fireEvent.click(create.getByRole("button", { name: "Create API client" }));
    await waitFor(() => expect(create.getByRole("button", { name: /Creating/ })).toBeDisabled());
    fireEvent.click(create.getByRole("button", { name: /Creating/ }));
    expect(mutations()).toHaveLength(1);
    finish(client());
  });
});

const tg = (over: object = {}) => ({ telegram_group_chat_id: "-100", telegram_bot_token_set: true, ...over });
function telegram(read: unknown, mutate: Reply = () => tg()) {
  return show(<ApiClientsTelegramSettings makerspace={space} />, (path, init) => init?.method ? mutate(path, init) : read);
}

describe("Telegram settings by token state", () => {
  it("a saved token reads Token saved and enables Clear", async () => {
    telegram(tg());
    expect(await screen.findByText("Token saved")).toBeVisible();
    expect(screen.getByRole("button", { name: /^Clear Telegram token/ })).toBeEnabled();
    expect(screen.getByRole("button", { name: /^Clear Telegram token/ })).not.toHaveAttribute("aria-disabled");
  });
  it("without a token the pill says so and Clear is disabled", async () => {
    telegram(tg({ telegram_bot_token_set: false }));
    expect(await screen.findByText("No token saved")).toBeVisible();
    expect(screen.getByRole("button", { name: /^Clear Telegram token/ })).toBeDisabled();
  });
  it("the stored token is never shown; a typed one is sent once and cleared, and both queries reload", async () => {
    const invalidate = telegram(tg());
    await screen.findByText("Token saved");
    const token = await field("Telegram bot token");
    expect(token).toHaveValue("");
    fireEvent.change(token, { target: { value: "123:ABC" } });
    fireEvent.click(screen.getByRole("button", { name: /Save/ }));
    await waitFor(() => expect(mutations()).toHaveLength(1));
    expect(JSON.parse(mutations()[0][1].body)).toEqual({ telegram_group_chat_id: "-100", telegram_bot_token: "123:ABC" });
    await waitFor(() => expect(token).toHaveValue(""));
    await waitFor(() => expect(invalidate).toHaveBeenCalledTimes(2));
  });
  it("clearing the token confirms first, says alerts stop, then sends an empty token", async () => {
    telegram(tg());
    await screen.findByText("Token saved");
    fireEvent.click(await screen.findByRole("button", { name: /^Clear Telegram token/ }));
    expect(screen.getByText("Telegram alerts will stop until a new token is saved.")).toBeVisible();
    expect(mutations()).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: /^Clear token/ }));
    await waitFor(() => expect(mutations()).toHaveLength(1));
    expect(JSON.parse(mutations()[0][1].body)).toEqual({ telegram_bot_token: "" });
  });
  it("a refused save shows the server's sentence in an alert and keeps the typed values", async () => {
    telegram(tg(), () => new StructuredApiError(403, { detail: "Only a Space Manager can change Telegram.", code: "forbidden" }));
    await screen.findByText("Token saved");
    const token = await field("Telegram bot token");
    fireEvent.change(token, { target: { value: "bad" } });
    fireEvent.click(screen.getByRole("button", { name: /Save/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Only a Space Manager can change Telegram.");
    expect(token).toHaveValue("bad");
  });
  it("a failed test alert is an alert that says delivery failed with the reason", async () => {
    telegram(tg(), () => ({ delivered: false, detail: "chat not found" }));
    const send = await screen.findByRole("button", { name: "Send Telegram test alert" });
    await waitFor(() => expect(send).toBeEnabled());
    fireEvent.click(send);
    expect(await screen.findByRole("alert")).toHaveTextContent("Telegram delivered: no - chat not found");
  });
  it("a second click on the test alert while it is sending sends one request", async () => {
    let finish: (value: unknown) => void = () => undefined;
    telegram(tg());
    api.staffRequest.mockImplementation((_path: string, init?: RequestInit) =>
      init?.method === "POST" ? new Promise(resolve => { finish = resolve; }) : Promise.resolve(tg()));
    const send = await screen.findByRole("button", { name: "Send Telegram test alert" });
    await waitFor(() => expect(send).toBeEnabled());
    fireEvent.click(send);
    await waitFor(() => expect(screen.getByRole("button", { name: /Sending/ })).toBeDisabled());
    expect(mutations()).toHaveLength(1);
    finish({ delivered: true });
  });
});
