import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { NetworkError, StructuredApiError } from "../../../../lib/api/errors";
import { AnalyticsProviderChoice } from "../AnalyticsProviderChoice";
import { GrafanaSettings } from "../GrafanaSettings";
import { grafanaKeys, type GrafanaConnection, type GrafanaTestResult } from "../grafanaApi";
import type { AnalyticsScope } from "../analyticsApi";

type Operation = "connection" | "replace token" | "remove token" | "test connection" | "provider";
type Reply = GrafanaConnection | GrafanaTestResult | undefined;
const { request } = vi.hoisted(() => ({ request: vi.fn<(path: string, init?: RequestInit) => Promise<Reply>>() }));
vi.mock("../../../../lib/api", async original => ({ ...await original<typeof import("../../../../lib/api")>(), staffRequest: request }));

const scope: AnalyticsScope = { kind: "space", makerspaceId: 7 };
const base = "/admin/makerspaces/7/grafana";
const settings: GrafanaConnection = {
  provider: "grafana", grafana_url: "https://grafana.example.org", token_set: true, token_updated_at: null,
  org_id: 2, dashboards: [], login_role: "grafana_reader", private_hosts_allowed: false,
  database: { host: "db", port: 5432, database: "db", schema: "analytics" },
};
const result: GrafanaTestResult = { ok: true, version: "11.3.0", dashboards_found: 0, checks: [] };
const operations: Record<Operation, [string, RequestInit]> = {
  connection: [`${base}/connection`, { method: "PATCH", body: JSON.stringify({
    grafana_url: "https://charts.example.org", org_id: 2, dashboards: [],
  }) }],
  "replace token": [`${base}/token`, { method: "POST", body: JSON.stringify({ token: "glsa_new_token" }) }],
  "remove token": [`${base}/token`, { method: "DELETE" }],
  "test connection": [`${base}/test`, { method: "POST" }],
  provider: [`${base}/connection`, { method: "PATCH", body: JSON.stringify({ provider: "both" }) }],
};
const writes = () => request.mock.calls.filter(([, init]) => Boolean(init?.method));

beforeEach(() => { request.mockReset(); });

async function mount(operation: Operation, write: () => Promise<Reply>, snapshot = settings) {
  request.mockImplementation(async (path, init) => {
    if (path === `${base}/connection` && !init?.method) return snapshot;
    const [route, options] = operations[operation];
    if (path === route && init?.method === options.method) return write();
    throw new Error(`Unexpected request ${path}`);
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  client.setQueryData(["analytics", 8, "grafana", "connection"], settings);
  render(<QueryClientProvider client={client}>
    {operation === "provider" ? <AnalyticsProviderChoice scope={scope} value="grafana" /> : <GrafanaSettings scope={scope} />}
  </QueryClientProvider>);
  if (operation === "provider") await screen.findByRole("radio", { name: /^Both/ });
  else await screen.findByDisplayValue(settings.grafana_url);
  return { client, invalidate };
}

function openRemoval() {
  fireEvent.click(screen.getByRole("button", { name: "Remove token" }));
  return screen.getByRole("dialog", { name: "Remove the Grafana token?" });
}

function prepareAction(operation: Operation) {
  switch (operation) {
    case "connection":
      fireEvent.change(screen.getByRole("textbox", { name: /^Grafana URL/ }), { target: { value: "https://charts.example.org" } });
      return screen.getByRole("button", { name: "Save Grafana connection" });
    case "replace token": {
      const token = screen.getByLabelText(/^Service-account token/);
      fireEvent.change(token, { target: { value: "glsa_new_token" } });
      return screen.getByRole("button", { name: "Replace token" });
    }
    case "remove token": return within(openRemoval()).getByRole("button", { name: "Remove" });
    case "test connection": return screen.getByRole("button", { name: "Test connection" });
    case "provider": return screen.getByRole("radio", { name: /^Both/ });
  }
}

const cases: Operation[] = ["connection", "replace token", "remove token", "test connection"];
it.each(cases)("guards the pending Grafana %s action and refreshes its scope and audit", async operation => {
  let finish!: (value: Reply) => void;
  const pending = new Promise<Reply>(resolve => { finish = resolve; });
  const { client, invalidate } = await mount(operation, () => pending);
  const action = prepareAction(operation);
  expect(writes()).toEqual([]);
  fireEvent.click(action);
  await waitFor(() => expect(action).toBeDisabled());
  fireEvent.click(action);
  expect(writes()).toEqual([operations[operation]]);
  expect(invalidate).not.toHaveBeenCalled();

  await act(async () => { finish(operation === "test connection" ? result : operation === "remove token" ? undefined : settings); });
  await waitFor(() => expect(client.isMutating()).toBe(0));
  expect(invalidate.mock.calls).toEqual([[{ queryKey: ["analytics", 7] }], [{ queryKey: ["audit"] }]]);
  expect(client.getQueryState(["analytics", 8, "grafana", "connection"])?.isInvalidated).toBe(false);
  expect(writes()).toEqual([operations[operation]]);
});

it("cancels Grafana token removal without sending a write", async () => {
  await mount("remove token", async () => undefined);
  const dialog = openRemoval();
  expect(dialog).toHaveAccessibleDescription("SpaceWorks stops reaching Grafana with it. Also delete the token in Grafana.");
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  await waitFor(() => expect(screen.queryByRole("dialog", { name: "Remove the Grafana token?" })).toBeNull());
  expect(writes()).toEqual([]);
});

type Refusal = { operation: Operation; status: number; code?: string; body: Record<string, unknown>; copy: string };
const refusals: Refusal[] = [
  { operation: "connection", status: 400, body: { grafana_url: ["Enter a valid URL."] }, copy: "Enter a valid URL." },
  { operation: "connection", status: 403, code: "permission_denied", body: { detail: "Only this space's Space Manager or the superadmin manages analytics." }, copy: "Only this space's Space Manager or the superadmin manages analytics." },
  { operation: "replace token", status: 400, body: { token: ["A Grafana token is 8 to 512 characters with no spaces."] }, copy: "A Grafana token is 8 to 512 characters with no spaces." },
  { operation: "replace token", status: 404, code: "module_disabled", body: { detail: "analytics is turned off for this makerspace.", module: "analytics" }, copy: "analytics is turned off for this makerspace." },
  { operation: "remove token", status: 404, code: "not_found", body: { detail: "Not found." }, copy: "This item doesn't exist or you can't access it." },
  { operation: "remove token", status: 409, code: "grafana_token_missing", body: { detail: "There is no Grafana token to revoke." }, copy: "There is no Grafana token to revoke." },
  { operation: "test connection", status: 409, code: "grafana_not_configured", body: { detail: "Save a Grafana URL first." }, copy: "Save a Grafana URL first." },
  { operation: "connection", status: 429, code: "throttled", body: { detail: "Request was throttled." }, copy: "Request was throttled." },
];
it.each(refusals)("shows Grafana $operation refusal $status $code without Retry", async ({ operation, status, code, body, copy }) => {
  const { client, invalidate } = await mount(operation, async () => { throw new StructuredApiError(status, { ...body, code }); });
  fireEvent.click(prepareAction(operation));
  expect(await screen.findByText(copy)).toBeVisible();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status, code });
  expect(writes()).toEqual([operations[operation]]);
  expect(client.getQueryData(grafanaKeys.connection(scope))).toEqual(settings);
  if (operation !== "test connection") expect(invalidate).not.toHaveBeenCalled();
});

const retryOperations: Operation[] = [...cases, "provider"];
it.each(retryOperations.flatMap(operation =>
  ["server", "network"].map(outage => ({ operation, outage })),
))("retries the original Grafana $operation request after a $outage outage", async ({ operation, outage }) => {
  const copy = outage === "server" ? "Grafana is temporarily unavailable." : "Try again.";
  const error = outage === "server"
    ? new StructuredApiError(503, { code: "service_unavailable", detail: copy }) : new NetworkError();
  const response = operation === "test connection" ? result : operation === "remove token" ? undefined : settings;
  const write = vi.fn<() => Promise<Reply>>().mockRejectedValueOnce(error).mockResolvedValueOnce(response);
  const { client, invalidate } = await mount(operation, write);
  fireEvent.click(prepareAction(operation));
  const retry = await screen.findByRole("button", { name: "Retry" });
  expect(screen.getByText(copy)).toBeVisible();
  expect(client.getMutationCache().getAll()[0].state.error).toBe(error);
  expect(writes()).toEqual([operations[operation]]);
  if (operation !== "test connection") expect(invalidate).not.toHaveBeenCalled();
  if (operation === "connection") {
    fireEvent.change(screen.getByRole("textbox", { name: /^Grafana URL/ }), { target: { value: "https://another.example.org" } });
  } else if (operation === "replace token") {
    fireEvent.change(screen.getByLabelText(/^Service-account token/), { target: { value: "glsa_other_token" } });
  }
  fireEvent.click(retry);
  await waitFor(() => expect(client.getMutationCache().getAll()[1]?.state.status).toBe("success"));
  expect(writes()).toEqual([operations[operation], operations[operation]]);
  await waitFor(() => {
    expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
    if (operation === "replace token") expect(screen.getByLabelText(/^Service-account token/)).toHaveValue("");
  });
});

const fieldRefusals: { operation: Operation; body: Record<string, unknown>; copy: string; field: () => HTMLElement }[] = [
  { operation: "connection", body: { grafana_url: ["Enter a valid URL."] }, copy: "Enter a valid URL.",
    field: () => screen.getByRole("textbox", { name: /^Grafana URL/ }) },
  { operation: "connection", body: { org_id: ["Ensure this value is less than or equal to 2147483647."] },
    copy: "Ensure this value is less than or equal to 2147483647.", field: () => screen.getByRole("textbox", { name: /^Organization ID/ }) },
  { operation: "replace token", body: { token: ["A Grafana token is 8 to 512 characters with no spaces."] },
    copy: "A Grafana token is 8 to 512 characters with no spaces.", field: () => screen.getByLabelText(/^Service-account token/) },
  { operation: "provider", body: { provider: ['"both" is not a valid choice.'] }, copy: '"both" is not a valid choice.',
    field: () => screen.getByRole("radio", { name: /^Both/ }) },
];
it.each(fieldRefusals)("puts the Grafana $operation validation message $copy on its field", async ({ operation, body, copy, field }) => {
  const { client, invalidate } = await mount(operation, async () => { throw new StructuredApiError(400, body); });
  fireEvent.click(prepareAction(operation));
  expect(await screen.findByText(copy)).toBeVisible();
  expect(field()).toHaveAttribute("aria-invalid", "true");
  expect(field()).toHaveAccessibleDescription(copy);
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 400, code: undefined });
  expect(invalidate).not.toHaveBeenCalled();
  expect(writes()).toEqual([operations[operation]]);
});

it("puts nested Grafana validation on the submitted dashboard field after blank rows are omitted", async () => {
  const copy = "This field may not be blank.";
  const error = new StructuredApiError(400, { dashboards: [{ title: [copy] }] });
  const { client, invalidate } = await mount("connection", async () => { throw error; });
  const add = screen.getByRole("button", { name: "Add Grafana dashboard" });
  fireEvent.click(add);
  fireEvent.click(add);
  fireEvent.change(screen.getByRole("textbox", { name: "Grafana dashboard 2 UID" }), { target: { value: "inventory" } });
  fireEvent.click(screen.getByRole("button", { name: "Save Grafana connection" }));
  expect(await screen.findByText(copy)).toBeVisible();
  expect(screen.getByRole("textbox", { name: "Grafana dashboard 2 title" })).toHaveAccessibleDescription(copy);
  expect(screen.getByRole("textbox", { name: "Grafana dashboard 1 title" })).not.toHaveAttribute("aria-invalid");
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 400, code: undefined });
  expect(invalidate).not.toHaveBeenCalled();
  expect(writes()).toEqual([[`${base}/connection`, { method: "PATCH", body: JSON.stringify({
    grafana_url: settings.grafana_url, org_id: 2, dashboards: [{ uid: "inventory", title: "", mode: "public", public_token: "" }],
  }) }]]);
});

it("puts a Grafana dashboard list refusal on the dashboard group", async () => {
  const copy = "A dashboard is listed once.";
  const error = new StructuredApiError(400, { dashboards: [copy] });
  const row = { uid: "inventory", title: "Inventory", mode: "render", public_token: "" };
  const snapshot: GrafanaConnection = { ...settings, dashboards: [{ ...row, mode: "render" }] };
  const { client, invalidate } = await mount("connection", async () => { throw error; }, snapshot);
  fireEvent.click(screen.getByRole("button", { name: "Add Grafana dashboard" }));
  fireEvent.change(screen.getByRole("textbox", { name: "Grafana dashboard 2 UID" }), { target: { value: row.uid } });
  fireEvent.change(screen.getByRole("textbox", { name: "Grafana dashboard 2 title" }), { target: { value: row.title } });
  fireEvent.change(screen.getByRole("combobox", { name: "Grafana dashboard 2 display" }), { target: { value: row.mode } });
  fireEvent.click(screen.getByRole("button", { name: "Save Grafana connection" }));
  expect(await screen.findByText(copy)).toBeVisible();
  expect(screen.getByRole("group", { name: "Grafana dashboards to show" })).toHaveAccessibleDescription(copy);
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 400, code: undefined });
  expect(invalidate).not.toHaveBeenCalled();
  expect(writes()).toEqual([[`${base}/connection`, { method: "PATCH", body: JSON.stringify({
    grafana_url: settings.grafana_url, org_id: settings.org_id, dashboards: [row, row],
  }) }]]);
});
