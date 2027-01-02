import { AnthiasSettings } from "../AnthiasSettings";
import { anthiasKeys, type AnthiasPlayer } from "../anthiasApi";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import type { ReactElement } from "react";
import { apiError } from "../../../lib/api/errors";
import { dismissToast, toastStore } from "../../../components/ui/toastStore";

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


const path = "/admin/makerspace/5/anthias-players";
const savedSecret = "must-never-appear";
const player: AnthiasPlayer & { password: string } = { id: 7, name: "Lab player", host_url: "https://player.test",
  username: "lab", has_password: true, password: savedSecret, api_version: "", anthias_version: "", status: "never", last_error: "", last_synced_at: null };

it("keeps the old password out of the form and masks and clears the new password after adding", async () => {
  staffRequest.mockResolvedValue(player);
  const { container, invalidate } = mount(<AnthiasSettings makerspaceId={5} players={[player]} allowPrivate={false} />);
  const password = screen.getByLabelText("Password (optional)");
  expect(password).toHaveValue("");
  expect(password).toHaveAttribute("type", "password");
  expect(container.innerHTML).not.toContain(savedSecret);
  fireEvent.change(screen.getByRole("textbox", { name: "Player name" }), { target: { value: "New player" } });
  fireEvent.change(screen.getByRole("textbox", { name: "Player address" }), { target: { value: "https://new.test" } });
  fireEvent.change(password, { target: { value: "new-secret" } });
  fireEvent.click(screen.getByRole("button", { name: "Add player" }));
  await waitFor(() => expect(password).toHaveValue(""));
  expect(staffRequest).toHaveBeenCalledExactlyOnceWith(path, { method: "POST",
    body: '{"name":"New player","host_url":"https://new.test","username":"","password":"new-secret"}' });
  expect(invalidate).toHaveBeenCalledExactlyOnceWith({ queryKey: anthiasKeys.players(5) });
  expect(container.innerHTML).not.toContain(savedSecret);
});

it("shows the player test outcome, syncs and confirms removal before deleting", async () => {
  staffRequest.mockImplementation(async url => url.endsWith("/test")
    ? { ok: false, reason: "blocked_address", api_version: "", anthias_version: "" } : player);
  const { invalidate } = mount(<AnthiasSettings makerspaceId={5} players={[player]} allowPrivate={false} />);
  fireEvent.click(screen.getByRole("button", { name: "Test connection" }));
  expect(await screen.findByText("That address is not allowed (loopback, link-local or cloud metadata).")).toBeVisible();
  const sync = screen.getByRole("button", { name: "Sync now" });
  await waitFor(() => { expect(sync).toBeEnabled(); expect(sync).not.toHaveAttribute("aria-disabled"); });
  fireEvent.click(sync);
  await waitFor(() => expect(invalidate).toHaveBeenCalledTimes(2));
  const remove = screen.getByRole("button", { name: /^Remove…?$/ });
  await waitFor(() => { expect(remove).toBeEnabled(); expect(remove).not.toHaveAttribute("aria-disabled"); });
  fireEvent.click(remove);
  const dialog = () => within(screen.getByRole("dialog", { name: "Remove this player?" }));
  expect(dialog().getByText("Space Works removes this player from the space and tries to delete the web assets it created on the player.")).toBeVisible();
  fireEvent.click(dialog().getByRole("button", { name: "Cancel" }));
  expect(staffRequest).toHaveBeenCalledTimes(2);
  fireEvent.click(remove);
  fireEvent.click(dialog().getByRole("button", { name: "Remove" }));
  await waitFor(() => expect(invalidate).toHaveBeenCalledTimes(3));
  expect(staffRequest.mock.calls).toEqual([
    [path + "/7/test", { method: "POST" }],
    [path + "/7/sync", { method: "POST" }],
    [path + "/7", { method: "DELETE" }],
  ]);
});

it("reports how many assets remain when a removed player could not be fully cleaned up", async () => {
  staffRequest.mockResolvedValue({ cleanup_failed_count: 2 });
  mount(<AnthiasSettings makerspaceId={5} players={[player]} allowPrivate={false} />);
  fireEvent.click(screen.getByRole("button", { name: /^Remove…?$/ }));
  fireEvent.click(within(screen.getByRole("dialog", { name: "Remove this player?" })).getByRole("button", { name: "Remove" }));
  const message = "Player removed. Delete the 2 remaining Space Works assets on the player.";
  await waitFor(() => expect(toastStore.snapshot()).toContainEqual(expect.objectContaining({ message, tone: "error" })));
  for (const row of toastStore.snapshot()) if (row.message === message) dismissToast(row.id);
});

it("edits a player without prefilling or sending its stored password", async () => {
  let finish!: (value: AnthiasPlayer) => void;
  staffRequest.mockImplementation(() => new Promise(resolve => { finish = resolve; }));
  const { container, invalidate } = mount(<AnthiasSettings makerspaceId={5} players={[player]} allowPrivate={false} />);
  const row = within(screen.getByRole("listitem"));
  fireEvent.click(row.getByRole("button", { name: "Edit player" }));
  expect(row.getByLabelText("Password (optional)")).toHaveValue("");
  expect(container.innerHTML).not.toContain(savedSecret);
  fireEvent.change(row.getByRole("textbox", { name: "Player name" }), { target: { value: "Upstairs" } });
  const save = row.getByRole("button", { name: "Save player" });
  fireEvent.click(save);
  await waitFor(() => expect(save).toBeDisabled());
  fireEvent.click(save);
  expect(staffRequest).toHaveBeenCalledExactlyOnceWith(path + "/7", { method: "PATCH",
    body: JSON.stringify({ name: "Upstairs", host_url: player.host_url, username: player.username }) });
  finish({ ...player, name: "Upstairs" });
  await waitFor(() => expect(invalidate).toHaveBeenCalledExactlyOnceWith({ queryKey: anthiasKeys.players(5) }));
  expect(await row.findByRole("button", { name: "Edit player" })).toBeEnabled();
  expect(row.getByRole("button", { name: "Edit player" })).not.toHaveAttribute("aria-disabled");
});

it("keeps the edit open on a typed refusal and replaces unknown player error codes with plain language", async () => {
  staffRequest.mockRejectedValue(apiError(400, { code: "invalid_host", detail: "Check the player address." }));
  const { client, invalidate } = mount(<AnthiasSettings makerspaceId={5}
    players={[{ ...player, status: "error", last_error: "unknown_failure" }]} allowPrivate={false} />);
  expect(screen.getByText("Error: The player did not answer as expected. Check the address, username and password.")).toBeVisible();
  expect(screen.queryByText(/unknown_failure/)).toBeNull();
  const row = within(screen.getByRole("listitem"));
  fireEvent.click(row.getByRole("button", { name: "Edit player" }));
  fireEvent.change(row.getByRole("textbox", { name: "Player address" }), { target: { value: "invalid" } });
  fireEvent.click(row.getByRole("button", { name: "Save player" }));
  expect(await row.findByRole("alert")).toHaveTextContent("Check the player address.");
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 400, code: "invalid_host" });
  expect(row.getByRole("textbox", { name: "Player address" })).toHaveValue("invalid");
  expect(invalidate).not.toHaveBeenCalled();
});

it.each([
  [404, "feature_disabled", "Anthias is switched off.", "Anthias is switched off.", false],
  [404, "not_found", "Not found.", "This item doesn't exist or you can't access it.", false],
  [409, "anthias_players_limit", "A space can register up to 10 players.", "A space can register up to 10 players.", false],
  [503, "unavailable", "Anthias settings are unavailable.", "Anthias settings are unavailable.", true],
] as const)("shows Anthias refusal or outage %s %s without changing the cache", async (status, code, detail, copy, retry) => {
  staffRequest.mockRejectedValue(apiError(status, { code, detail }));
  const { client, invalidate } = mount(<AnthiasSettings makerspaceId={5} players={[player]} allowPrivate={false} />);
  fireEvent.change(screen.getByRole("textbox", { name: "Player name" }), { target: { value: "New player" } });
  fireEvent.change(screen.getByRole("textbox", { name: "Player address" }), { target: { value: "https://new.test" } });
  fireEvent.click(screen.getByRole("button", { name: "Add player" }));
  expect(await screen.findByText(copy)).toBeVisible();
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status, code });
  if (retry) expect(screen.getByRole("button", { name: "Retry" })).toBeEnabled();
  else expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(invalidate).not.toHaveBeenCalled();
});
