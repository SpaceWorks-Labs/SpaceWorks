import { DisplayRow } from "../DisplayRow";
import { DisplaysSettings } from "../DisplaysSettings";
import { PublicPageSettings } from "../PublicPageSettings";
import { spaceNowKeys, type AdminDisplay } from "../api";
import { anthiasKeys, type AnthiasPlayer } from "../anthiasApi";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import type { ReactElement } from "react";
import { apiError } from "../../../lib/api/errors";
import { isUsable } from "../../../test/controls";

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


const base = "/admin/makerspace/5";
const path = base + "/presence-displays";
const config = { name: "", panels: ["here_now", "calendar", "machines"], rotation_seconds: 15, announcement: "",
  layout: "playlist", theme: "dark", privacy: "profiles", refresh_seconds: 30, slide_seconds: {} } as const;
const row: AdminDisplay = { ...config, panels: [...config.panels], id: 3, player_ids: [], claimed_at: "2026-10-10T00:00:00Z",
  last_seen_at: null, online: false, has_link: true, url: "https://lab.test/display#old-address" };
const player: AnthiasPlayer = { id: 7, name: "Workshop player", host_url: "https://player.test", username: "", has_password: true,
  api_version: "", anthias_version: "", status: "never", last_error: "", last_synced_at: null };
const writes = () => staffRequest.mock.calls.filter(([, init]) => init?.method);
const now = { sections: ["here_now"], privacy: "profiles", refresh_seconds: 30 };
const issued = "https://lab.test/display#fresh-address";

it("pairs a typed code, guards the pending write and refreshes the screen and player lists", async () => {
  let complete!: (value: unknown) => void;
  staffRequest.mockImplementation(async (url, init) => {
    if (url === path && init?.method === "POST") return new Promise(resolve => { complete = resolve; });
    if (url.endsWith("/anthias-players")) return { players: [], enabled: false };
    if (url.endsWith("/presence-now-config")) return now;
    return { displays: [], enabled: true };
  });
  const { invalidate } = mount(<DisplaysSettings makerspaceId={5} />);
  const code = screen.getByRole("textbox", { name: "Pairing code" });
  const pair = screen.getByRole("button", { name: /Pair screen/ });
  // Blocked with a visible reason: focusable and aria-disabled; while the write is pending it is disabled outright.
  expect(pair).toHaveAttribute("aria-disabled", "true");
  expect(pair).toHaveAccessibleDescription("Enter the code shown on the screen and choose a section.");
  fireEvent.change(code, { target: { value: "ab1234" } });
  await waitFor(() => expect(isUsable(pair)).toBe(true));
  fireEvent.click(pair);
  await waitFor(() => expect(pair).toBeDisabled());
  fireEvent.click(pair);
  expect(writes()).toEqual([[path, { method: "POST", body: JSON.stringify({ code: "AB1234", ...config }) }]]);
  complete({ ...row, has_link: false, url: "" });
  await waitFor(() => expect(code).toHaveValue(""));
  expect(invalidate).toHaveBeenCalledWith({ queryKey: spaceNowKeys.admin(5) });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: anthiasKeys.players(5) });
});

it("provisions a link without posting a pairing code and reveals only the newly issued address", async () => {
  let rows: AdminDisplay[] = [];
  staffRequest.mockImplementation(async (url, init) => {
    if (url === path + "/link" && init?.method === "POST") { rows = [row]; return { ...row, url: issued }; }
    if (url.endsWith("/anthias-players")) return { players: [], enabled: false };
    if (url.endsWith("/presence-now-config")) return now;
    return { displays: rows, enabled: true };
  });
  mount(<DisplaysSettings makerspaceId={5} />);
  const makeLink = screen.getByRole("button", { name: "Make a screen link" });
  await waitFor(() => { expect(makeLink).toBeEnabled(); expect(makeLink).not.toHaveAttribute("aria-disabled"); });
  fireEvent.click(makeLink);
  expect(await screen.findByRole("textbox", { name: "Screen address" })).toHaveValue(issued);
  expect(screen.queryByDisplayValue(row.url)).not.toBeInTheDocument();
  expect(writes()).toEqual([[path + "/link", { method: "POST", headers: { "Idempotency-Key": expect.any(String) }, body: JSON.stringify(config) }]]);
});

it("clears an old Anthias assignment on a code-paired screen without offering new assignments", async () => {
  const onChanged = vi.fn();
  staffRequest.mockResolvedValue(row);
  mount(<ul><DisplayRow makerspaceId={5} spaceName="Lab" row={{ ...row, has_link: false, player_ids: [player.id] }}
    players={[player]} onChanged={onChanged} /></ul>);
  expect(screen.getByText(/Anthias needs a screen link/)).toBeVisible();
  expect(screen.queryByRole("checkbox", { name: player.name })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Remove Anthias assignments" }));
  await waitFor(() => expect(onChanged).toHaveBeenCalledOnce());
  expect(writes()).toEqual([[path + "/3/players", { method: "PUT", body: '{"player_ids":[]}' }]]);
});

it("reuses the provision key when a link request returns an outage", async () => {
  staffRequest.mockImplementation(async (url, init) => {
    if (url.endsWith("/link") && init?.method === "POST") {
      if (writes().length === 1) throw apiError(503, { code: "unavailable", detail: "Screen links are unavailable." });
      return { ...row, url: issued };
    }
    if (url.endsWith("/anthias-players")) return { players: [], enabled: false };
    if (url.endsWith("/presence-now-config")) return now;
    return { displays: [], enabled: true };
  });
  const { client } = mount(<DisplaysSettings makerspaceId={5} />);
  const makeLink = screen.getByRole("button", { name: "Make a screen link" });
  await waitFor(() => { expect(makeLink).toBeEnabled(); expect(makeLink).not.toHaveAttribute("aria-disabled"); });
  fireEvent.click(makeLink);
  expect(await screen.findByText("Screen links are unavailable.")).toBeVisible();
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 503, code: "unavailable" });
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  await waitFor(() => expect(writes()).toHaveLength(2));
  expect(writes()[0][1].headers["Idempotency-Key"]).toEqual(expect.any(String));
  expect(writes()[1]).toEqual(writes()[0]);
});

it.each([
  [404, "invalid_pairing_code", "That code is not recognised or has expired. Check the screen.", "That code is not recognised or has expired. Check the screen.", false],
  [404, "not_found", "Not found.", "This item doesn't exist or you can't access it.", false],
  [404, "feature_disabled", "Public displays are switched off.", "Public displays are switched off.", false],
  [403, "permission_denied", "You do not have permission to perform this action.", "You do not have permission to perform this action.", false],
  [503, "unavailable", "Pairing is unavailable.", "Pairing is unavailable.", true],
] as const)("retains the pairing code on %s %s and offers Retry for the outage", async (status, code, detail, copy, retry) => {
  staffRequest.mockImplementation(async (url, init) => {
    if (url === path && init?.method === "POST") throw apiError(status, { code, detail });
    if (url.endsWith("/anthias-players")) return { players: [], enabled: false };
    if (url.endsWith("/presence-now-config")) return now;
    return { displays: [], enabled: true };
  });
  const { client, invalidate } = mount(<DisplaysSettings makerspaceId={5} />);
  const input = screen.getByRole("textbox", { name: "Pairing code" });
  fireEvent.change(input, { target: { value: "AB1234" } });
  const pair = screen.getByRole("button", { name: /Pair screen/ });
  await waitFor(() => expect(isUsable(pair)).toBe(true));
  fireEvent.click(pair);
  expect(await screen.findByText(copy)).toBeVisible();
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status, code });
  expect(input).toHaveValue("AB1234");
  if (retry) expect(screen.getByRole("button", { name: "Retry" })).toBeEnabled();
  else expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(invalidate).not.toHaveBeenCalled();
});

it("shows loading and empty states, and blocks screen creation when public displays are off", async () => {
  let finish!: (value: unknown) => void;
  staffRequest.mockImplementation(async (url) => {
    if (url === path) return new Promise(resolve => { finish = resolve; });
    if (url.endsWith("/presence-now-config")) return now;
    return { players: [], enabled: false };
  });
  mount(<DisplaysSettings makerspaceId={5} />);
  expect(screen.getByLabelText("Loading screens…")).toBeVisible();
  expect(screen.queryByText("No screens yet")).toBeNull();
  fireEvent.change(screen.getByRole("textbox", { name: "Pairing code" }), { target: { value: "AB1234" } });
  await waitFor(() => expect(finish).toBeTypeOf("function"));
  finish({ displays: [], enabled: false });
  expect(await screen.findByText("No screens yet")).toBeVisible();
  // The notice is carried by each blocked action (one per button), not repeated in a separate paragraph.
  expect(screen.getAllByText("Turn on public displays to pair a screen or make a screen link.")).toHaveLength(2);
  for (const name of ["Pair screen", "Make a screen link"]) {
    const button = screen.getByRole("button", { name });
    expect(button).toHaveAttribute("aria-disabled", "true");
    expect(button).toHaveAccessibleDescription("Turn on public displays to pair a screen or make a screen link.");
    fireEvent.click(button);
  }
  expect(writes()).toEqual([]);
});

it("uses the visible slide label as the input’s accessible name", async () => {
  staffRequest.mockResolvedValue(now);
  mount(<ul><DisplayRow makerspaceId={5} spaceName="Lab" row={row} players={[]} onChanged={vi.fn()} /></ul>);
  const slides = within(screen.getByRole("group", { name: "Seconds per slide" }));
  expect(slides.getByRole("spinbutton", { name: "Here now" })).toHaveAccessibleName("Here now");
});

it("updates a screen and its players with separate requests", async () => {
  const onChanged = vi.fn();
  staffRequest.mockResolvedValue(row);
  mount(<ul><DisplayRow makerspaceId={5} spaceName="Lab" row={row} players={[player]} onChanged={onChanged} /></ul>);
  fireEvent.change(screen.getByRole("textbox", { name: "Screen name" }), { target: { value: "Lobby" } });
  fireEvent.click(screen.getByRole("button", { name: /Save changes/ }));
  await waitFor(() => expect(onChanged).toHaveBeenCalledTimes(1));
  const assign = within(screen.getByRole("group", { name: "Show on these Anthias players" })).getByRole("checkbox", { name: player.name });
  await waitFor(() => expect(assign).toBeEnabled());
  fireEvent.click(assign);
  await waitFor(() => expect(onChanged).toHaveBeenCalledTimes(2));
  expect(writes()).toEqual([
    [path + "/3", { method: "PATCH", body: JSON.stringify({ ...config, name: "Lobby" }) }],
    [path + "/3/players", { method: "PUT", body: '{"player_ids":[7]}' }],
  ]);
});

it("cancels screen unpairing and confirms both link rotation and unpairing", async () => {
  const onChanged = vi.fn();
  const onIssued = vi.fn();
  staffRequest.mockResolvedValue({ ...row, url: issued });
  mount(<ul><DisplayRow makerspaceId={5} spaceName="Lab" row={row} players={[]} onChanged={onChanged} onIssued={onIssued} /></ul>);
  fireEvent.click(screen.getByRole("button", { name: /^Unpair…?$/ }));
  const unpair = () => within(screen.getByRole("dialog", { name: "Unpair this screen?" }));
  expect(unpair().getByText("The screen stops showing this space at once and shows a new pairing code.")).toBeVisible();
  fireEvent.click(unpair().getByRole("button", { name: "Cancel" }));
  expect(writes()).toEqual([]);
  fireEvent.click(screen.getByRole("button", { name: /^New address…?$/ }));
  const rotate = within(screen.getByRole("dialog", { name: "Replace this address?" }));
  expect(rotate.getByText("The old address stops working. Players you chose below are updated automatically; a player you added by hand needs the new address.")).toBeVisible();
  fireEvent.click(rotate.getByRole("button", { name: "Replace" }));
  await waitFor(() => expect(onIssued).toHaveBeenCalledExactlyOnceWith(issued));
  const launcher = screen.getByRole("button", { name: /^Unpair…?$/ });
  await waitFor(() => { expect(launcher).toBeEnabled(); expect(launcher).not.toHaveAttribute("aria-disabled"); });
  fireEvent.click(launcher);
  fireEvent.click(unpair().getByRole("button", { name: "Unpair" }));
  await waitFor(() => expect(onChanged).toHaveBeenCalledTimes(2));
  expect(writes()).toEqual([
    [path + "/3/link", { method: "POST" }],
    [path + "/3", { method: "DELETE" }],
  ]);
});

it("refreshes the public page settings after saving and places a refused interval on its field", async () => {
  const url = base + "/presence-now-config";
  let value = now;
  staffRequest.mockImplementation(async (_url, init) => {
    if (init?.method === "PUT") {
      const next = JSON.parse(init.body);
      if (next.refresh_seconds > 300) throw apiError(400, { refresh_seconds: ["Ensure this value is less than or equal to 300."] });
      value = next;
    }
    return value;
  });
  const { client, invalidate } = mount(<PublicPageSettings makerspaceId={5} />);
  const field = () => screen.getByRole("textbox", { name: "Refresh every (seconds)" });
  const save = () => screen.getByRole("button", { name: /Save page settings/ });
  fireEvent.change(await screen.findByRole("textbox", { name: "Refresh every (seconds)" }), { target: { value: "500" } });
  fireEvent.click(save());
  await waitFor(() => expect(field()).toHaveAccessibleDescription("Between 10 and 600. Ensure this value is less than or equal to 300."));
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 400, code: undefined });
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(invalidate).not.toHaveBeenCalled();
  fireEvent.change(field(), { target: { value: "45" } });
  fireEvent.click(save());
  await waitFor(() => expect(client.getQueryData(anthiasKeys.nowConfig(5))).toEqual({ ...now, refresh_seconds: 45 }));
  expect(writes()).toEqual([500, 45].map(refresh_seconds => [url, { method: "PUT", body: JSON.stringify({ ...now, refresh_seconds }) }]));
  expect(invalidate).toHaveBeenCalledWith({ queryKey: anthiasKeys.nowConfig(5) });
});

it.each([
  [404, "not_found", "Not found.", "This item doesn't exist or you can't access it.", false],
  [404, "feature_disabled", "Public displays are switched off.", "Public displays are switched off.", false],
  [503, "unavailable", "Screen settings are unavailable.", "Screen settings are unavailable.", true],
] as const)("keeps an edited screen draft after %s %s", async (status, code, detail, copy, retry) => {
  staffRequest.mockRejectedValue(apiError(status, { code, detail }));
  const onChanged = vi.fn();
  const { client } = mount(<ul><DisplayRow makerspaceId={5} spaceName="Lab" row={row} players={[]} onChanged={onChanged} /></ul>);
  const name = screen.getByRole("textbox", { name: "Screen name" });
  fireEvent.change(name, { target: { value: "Lobby" } });
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  expect(await screen.findByText(copy)).toBeVisible();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status, code });
  expect(name).toHaveValue("Lobby");
  if (retry) expect(screen.getByRole("button", { name: "Retry" })).toBeEnabled();
  else expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(onChanged).not.toHaveBeenCalled();
  expect(writes()).toEqual([[path + "/3", { method: "PATCH", body: JSON.stringify({ ...config, name: "Lobby" }) }]]);
});

it.each([
  [403, "permission_denied", "You do not have permission to perform this action.", "You do not have permission to perform this action.", false],
  [404, "not_found", "Not found.", "This item doesn't exist or you can't access it.", false],
  [503, "unavailable", "Now settings are unavailable.", "Now settings are unavailable.", true],
] as const)("shows Now settings refusal or outage %s %s without resetting the form", async (status, code, detail, copy, retry) => {
  const url = base + "/presence-now-config";
  staffRequest.mockImplementation(async (_path, init) => {
    if (init?.method === "PUT") throw apiError(status, { code, detail });
    return now;
  });
  const { client, invalidate } = mount(<PublicPageSettings makerspaceId={5} />);
  const refresh = await screen.findByRole("textbox", { name: "Refresh every (seconds)" });
  fireEvent.change(refresh, { target: { value: "90" } });
  fireEvent.click(screen.getByRole("button", { name: "Save page settings" }));
  expect(await screen.findByText(copy)).toBeVisible();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status, code });
  expect(refresh).toHaveValue("90");
  if (retry) expect(screen.getByRole("button", { name: "Retry" })).toBeEnabled();
  else expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(invalidate).not.toHaveBeenCalled();
  expect(writes()).toEqual([[url, { method: "PUT", body: JSON.stringify({ ...now, refresh_seconds: 90 }) }]]);
});
