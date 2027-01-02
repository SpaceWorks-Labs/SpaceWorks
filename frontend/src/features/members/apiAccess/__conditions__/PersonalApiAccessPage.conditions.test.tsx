import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError, memberRequest } from "../../../../lib/api";
import { connectedAppsKey, accessTokensKey } from "../personalApiAccessApi";
import { PersonalApiAccessPage } from "../PersonalApiAccessPage";

vi.mock("../../../../lib/api", async (importOriginal) => ({
  ...await importOriginal<typeof import("../../../../lib/api")>(), memberRequest: vi.fn(),
}));
vi.mock("../../MemberAuthPanel", () => ({ MemberAuthPanel: () => <p>Sign in</p> }));

const request = vi.mocked(memberRequest);
const tokenPath = "/auth/access-tokens";
const appsPath = "/auth/connected-apps";
const app = { application_id: 6, app_name: "Workshop sync", space_name: "Lab", scopes: [], granted_at: "2026-11-01T00:00:00Z" };
const catalog = { staff_spaces: [{ id: "7", name: "Lab" }], scopes: [
  { value: "staff:read", label: "Read staff records", description: "Read records in one space.", needs_space: true },
] };
const token = { id: 9, name: "Workshop job", scopes: ["staff:read"], created_at: "2026-11-01T00:00:00Z",
  expires_at: "2027-01-01T00:00:00Z", last_used_at: null, revoked_at: null, makerspace: 7 };
const tokenBody = { name: "Workshop job", scopes: ["staff:read"], makerspace: 7, expires_in_days: 30 };

beforeEach(() => { request.mockReset(); });

function api(write: (path: string) => unknown, liveApps = () => [app], liveTokens = () => [token]) {
  request.mockImplementation(async (path, init) => {
    if (init?.method) return write(path);
    if (path === tokenPath) return liveTokens();
    if (path === appsPath) return liveApps();
    if (path === "/auth/access-token-scopes") return catalog;
    throw new Error(`Unexpected request: ${path}`);
  });
}

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter><PersonalApiAccessPage /></MemoryRouter></QueryClientProvider>);
  return client;
}

async function fillToken() {
  fireEvent.change(await screen.findByLabelText("Name"), { target: { value: tokenBody.name } });
  fireEvent.click(await screen.findByRole("checkbox", { name: /Read staff records/ }));
  const create = screen.getByRole("button", { name: "Create token" });
  expect(create).toBeDisabled();
  fireEvent.change(screen.getByLabelText("Space (staff scopes apply to one space)"), { target: { value: "7" } });
  fireEvent.change(screen.getByLabelText("Expires after (days, up to 365)"), { target: { value: "30" } });
  fireEvent.click(create);
}

it("creates a scoped token once, reveals the secret and refreshes tokens", async () => {
  let finish!: (response: typeof token & { token: string }) => void;
  let tokens: typeof token[] = [];
  api(() => new Promise<typeof token & { token: string }>((done) => { finish = done; }), undefined, () => tokens);
  const client = show();
  const invalidate = vi.spyOn(client, "invalidateQueries");
  await fillToken();
  const pending = await screen.findByRole("button", { name: "Creating…" });
  expect(pending).toBeDisabled();
  fireEvent.click(pending);
  expect(request.mock.calls.filter(([, init]) => init?.method === "POST")).toEqual([
    [tokenPath, { method: "POST", headers: { "Idempotency-Key": expect.stringMatching(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i) }, body: JSON.stringify(tokenBody) }],
  ]);
  tokens = [token];
  finish({ ...token, token: "one-time-secret" });
  expect(await screen.findByText("one-time-secret")).toBeVisible();
  expect(await screen.findByText(token.name)).toBeVisible();
  expect(invalidate).toHaveBeenCalledWith({ queryKey: accessTokensKey });
});

it("disconnects an app only after confirmation, then refreshes both lists", async () => {
  let apps = [app];
  api(() => { apps = []; }, () => apps);
  const invalidate = vi.spyOn(show(), "invalidateQueries");
  const launch = await screen.findByRole("button", { name: `Disconnect ${app.app_name}` });
  fireEvent.click(launch);
  const dialog = screen.getByRole("dialog", { name: `Disconnect ${app.app_name}?` });
  expect(within(dialog).getByText("The app loses access at once and must ask you again.")).toBeVisible();
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(request.mock.calls.filter(([, init]) => init?.method === "DELETE")).toEqual([]);
  fireEvent.click(launch);
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Disconnect" }));
  expect(await screen.findByText("No apps are connected to your account.")).toBeVisible();
  expect(request.mock.calls.filter(([, init]) => init?.method === "DELETE")).toEqual([
    [`${appsPath}/6`, { method: "DELETE" }],
  ]);
  expect(invalidate).toHaveBeenCalledWith({ queryKey: accessTokensKey });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: connectedAppsKey });
});

it("places a staff-space validation error on its field", async () => {
  api(() => { throw new StructuredApiError(400, { makerspace: ["You hold no staff role in that space."] }); });
  show();
  await fillToken();
  await screen.findByText("You hold no staff role in that space.");
  expect(screen.getByLabelText("Space (staff scopes apply to one space)")).toHaveAccessibleDescription("You hold no staff role in that space.");
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});

for (const [title, code, copy] of [
  ["shows space_read_only when a token request is refused without Retry", "space_read_only", "This space is read-only: you can view and export, but nothing new can be created."],
  ["shows space_suspended when a token request is refused without Retry", "space_suspended", "This space is paused by the platform operator. Nothing can be changed until it reopens."],
] as const) {
  it(title, async () => {
    api(() => { throw new StructuredApiError(423, { code, detail: "Raw gate refusal" }); });
    show();
    await fillToken();
    expect(await screen.findByText(copy)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
    expect(request).toHaveBeenCalledWith(tokenPath, { method: "POST", headers: { "Idempotency-Key": expect.stringMatching(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i) }, body: JSON.stringify(tokenBody) });
  });
}

it("closes a concealed revoke refusal and retries a service outage", async () => {
  let refusal = new StructuredApiError(404, { code: "not_found", detail: "Not found." });
  api(() => { throw refusal; });
  show();
  fireEvent.click(await screen.findByRole("button", { name: `Revoke ${token.name}` }));
  let dialog = screen.getByRole("dialog", { name: `Revoke ${token.name}?` });
  fireEvent.click(within(dialog).getByRole("button", { name: "Revoke" }));
  expect(await within(dialog).findByText("This item doesn't exist or you can't access it.")).toBeVisible();
  expect(within(dialog).queryByRole("button", { name: "Retry" })).toBeNull();
  fireEvent.click(within(dialog).getByRole("button", { name: "Close" }));
  expect(request.mock.calls.filter(([, init]) => init?.method === "DELETE")).toHaveLength(1);

  refusal = new StructuredApiError(503, { code: "unavailable", detail: "Token service is unavailable." });
  fireEvent.click(screen.getByRole("button", { name: `Revoke ${token.name}` }));
  dialog = screen.getByRole("dialog", { name: `Revoke ${token.name}?` });
  fireEvent.click(within(dialog).getByRole("button", { name: "Revoke" }));
  expect(await within(dialog).findByText("Token service is unavailable.")).toBeVisible();
  fireEvent.click(within(dialog).getByRole("button", { name: "Retry" }));
  await waitFor(() => expect(request.mock.calls.filter(([, init]) => init?.method === "DELETE")).toEqual(
    Array.from({ length: 3 }, () => [`${tokenPath}/9`, { method: "DELETE" }]),
  ));
});
