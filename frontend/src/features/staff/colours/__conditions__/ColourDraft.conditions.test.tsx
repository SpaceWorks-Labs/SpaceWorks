import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { NetworkError, StructuredApiError } from "../../../../lib/api/errors";
import { MakerspaceThemeSettings } from "../../MakerspaceThemeSettings";
import type { Makerspace } from "../../StaffPanels";

const { request } = vi.hoisted(() => ({ request: vi.fn<(path: string, init: RequestInit) => Promise<Makerspace>>() }));
vi.mock("../../../../lib/api", () => ({ staffRequest: request }));

const logo = "https://example.com/logo.png";
const palette = { mode: "light", primary_color: "", accent_color: "", logo_url: logo };
const space: Makerspace = {
  id: 7, name: "Brand", slug: "brand", public_code: "BRAND", frontend_domain: null,
  telegram_group_chat_id: "", hidden_from_central_directory: false, theme_config: palette,
};
const next = { ...palette, primary_color: "#004400" };
const nextSpace: Makerspace = { ...space, theme_config: next };
const patch = (theme: Record<string, string>) => ["/admin/makerspaces/7", { method: "PATCH", body: JSON.stringify({ theme_config: theme }) }];

beforeEach(() => { request.mockReset(); });

function mount() {
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const editor = (settings: Makerspace) => <QueryClientProvider client={client}>
    <MakerspaceThemeSettings makerspace={space} settings={settings} loading={false} />
  </QueryClientProvider>;
  const view = render(editor(space));
  const primary = screen.getByRole("textbox", { name: "Primary fill" });
  fireEvent.change(primary, { target: { value: "  #004400  " } });
  return { client, invalidate, primary, refresh: () => view.rerender(editor(nextSpace)) };
}

it("guards a pending colour save and undo and refreshes the submitted settings", async () => {
  let finishSave!: (value: Makerspace) => void;
  let finishUndo!: (value: Makerspace) => void;
  request.mockReturnValueOnce(new Promise(resolve => { finishSave = resolve; }))
    .mockReturnValueOnce(new Promise(resolve => { finishUndo = resolve; }));
  const { invalidate, primary, refresh } = mount();
  const save = screen.getByRole("button", { name: "Save changes" });
  const form = save.closest("form");
  if (!form) throw new Error("Colour editor form is missing");
  act(() => { fireEvent.submit(form); fireEvent.submit(form); });
  expect(await screen.findByRole("button", { name: "Saving…" })).toBeDisabled();
  expect(primary).toBeDisabled();
  fireEvent.submit(form);
  expect(request.mock.calls).toEqual([patch(next)]);
  expect(invalidate).not.toHaveBeenCalled();

  await act(async () => { finishSave(nextSpace); });
  await waitFor(() => expect(screen.getByRole("button", { name: "Save changes" })).toBeEnabled());
  refresh();
  const undo = await screen.findByRole("button", { name: "Undo last save" });
  act(() => { fireEvent.click(undo); fireEvent.click(undo); });
  await waitFor(() => expect(undo).toBeDisabled());
  fireEvent.click(undo);
  expect(request.mock.calls).toEqual([patch(next), patch(palette)]);

  await act(async () => { finishUndo(space); });
  await waitFor(() => expect(screen.queryByRole("button", { name: "Undo last save" })).toBeNull());
  for (const queryKey of [["makerspace-settings", 7], ["tenant-bootstrap", "brand"], ["member"]]) {
    expect(invalidate.mock.calls.filter(([filters]) => JSON.stringify(filters?.queryKey) === JSON.stringify(queryKey))).toHaveLength(2);
  }
  expect(request.mock.calls).toEqual([patch(next), patch(palette)]);
});

it.each<[number, string, string, string]>([
  [403, "permission_denied", "You do not have permission to perform this action.", "You do not have permission to perform this action."],
  [404, "not_found", "Not found.", "This item doesn't exist or you can't access it."],
  [423, "space_read_only", "Space is read-only.", "This space is read-only: you can view and export, but nothing new can be created."],
  [429, "throttled", "Request was throttled.", "Request was throttled."],
])("retains the colour draft on %s %s without Retry or cache refresh", async (status, code, detail, copy) => {
  request.mockRejectedValue(new StructuredApiError(status, { code, detail }));
  const { client, invalidate, primary } = mount();
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  expect(await screen.findByText(copy)).toBeVisible();
  expect(primary).toHaveValue("  #004400  ");
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Undo last save" })).toBeNull();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status, code });
  expect(request.mock.calls).toEqual([patch(next)]);
  expect(invalidate).not.toHaveBeenCalled();
});

const outages = ["server", "network"];
const outageCopy = (outage: string) => outage === "server" ? "Colours are temporarily unavailable."
  : "We couldn't reach the server. Check your connection, then try again.";
const outageError = (outage: string) => outage === "server"
  ? new StructuredApiError(503, { code: "service_unavailable", detail: outageCopy(outage) })
  : new NetworkError();

it.each(outages)("retries the original colour save after a %s outage and keeps Undo available", async outage => {
  const error = outageError(outage);
  request.mockRejectedValueOnce(error).mockResolvedValueOnce(nextSpace).mockResolvedValueOnce(space);
  const { client, invalidate, primary, refresh } = mount();
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  const retry = await screen.findByRole("button", { name: "Retry" });
  expect(screen.getByText(outageCopy(outage))).toBeVisible();
  expect(primary).toHaveValue("  #004400  ");
  expect(client.getMutationCache().getAll()[0].state.error).toBe(error);
  expect(request.mock.calls).toEqual([patch(next)]);
  expect(invalidate).not.toHaveBeenCalled();

  fireEvent.change(primary, { target: { value: "#006e63" } });
  fireEvent.click(retry);
  await waitFor(() => expect(client.getMutationCache().getAll()[1]?.state.status).toBe("success"));
  expect(request.mock.calls).toEqual([patch(next), patch(next)]);
  refresh();
  fireEvent.click(await screen.findByRole("button", { name: "Undo last save" }));
  await waitFor(() => expect(client.getMutationCache().getAll()[2]?.state.status).toBe("success"));
  expect(request.mock.calls).toEqual([patch(next), patch(next), patch(palette)]);
});

it.each(outages)("retries the original colour undo after a %s outage and clears it on success", async outage => {
  const error = outageError(outage);
  request.mockResolvedValueOnce(nextSpace).mockRejectedValueOnce(error).mockResolvedValueOnce(space);
  const { client, invalidate, refresh } = mount();
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  await waitFor(() => expect(client.getMutationCache().getAll()[0]?.state.status).toBe("success"));
  refresh();
  fireEvent.click(await screen.findByRole("button", { name: "Undo last save" }));
  const retry = await screen.findByRole("button", { name: "Retry" });
  expect(screen.getByText(outageCopy(outage))).toBeVisible();
  expect(client.getMutationCache().getAll()[1].state.error).toBe(error);
  expect(request.mock.calls).toEqual([patch(next), patch(palette)]);
  const settingsInvalidations = () => invalidate.mock.calls.filter(([filters]) =>
    JSON.stringify(filters?.queryKey) === JSON.stringify(["makerspace-settings", 7]));
  expect(settingsInvalidations()).toHaveLength(1);

  fireEvent.click(retry);
  await waitFor(() => expect(screen.queryByRole("button", { name: "Undo last save" })).toBeNull());
  expect(request.mock.calls).toEqual([patch(next), patch(palette), patch(palette)]);
  expect(settingsInvalidations()).toHaveLength(2);
});
