import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";
import { SavedViewsMenu, type SavedView } from "../SavedViewsMenu";
import { StaffListContext } from "../StaffListContext";

const { request } = vi.hoisted(() => ({ request: vi.fn<(path: string, init?: RequestInit) => Promise<unknown>>() }));
vi.mock("../../../lib/api", () => ({ staffRequest: request }));

const path = "/admin/makerspaces/7/saved-views";
const view: SavedView = { id: 3, owner_username: "manager", name: "Drills", state: { q: "drill" }, shared: false };
const writes = () => request.mock.calls.filter(([, init]) => init?.method === "DELETE");
const deletion = [`${path}/3`, { method: "DELETE" }];

beforeEach(() => { request.mockReset(); });

async function openDelete(remove: () => Promise<void>) {
  let deleted = false;
  request.mockImplementation(async (url, init) => {
    if (url === `${path}/3` && init?.method === "DELETE") {
      await remove();
      deleted = true;
      return;
    }
    if (url === `${path}?entity=inventory&page=1` && !init?.method) {
      return { count: deleted ? 0 : 1, next: null, previous: null, results: deleted ? [] : [view] };
    }
    throw new Error(`Unexpected request ${url}`);
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><StaffListContext.Provider value={{ ownerName: "manager", canShare: true }}>
    <SavedViewsMenu makerspaceId={7} entity="inventory" state={{}} onRestore={vi.fn<() => void>()} />
  </StaffListContext.Provider></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "Views" }));
  await screen.findByRole("menuitem", { name: "Drills" });
  fireEvent.click(screen.getByRole("menuitem", { name: "Manage views…" }));
  fireEvent.click(screen.getByRole("button", { name: "Delete Drills" }));
  return { client, dialog: screen.getByRole("dialog", { name: "Delete saved view?" }) };
}

it("names the saved view, waits for confirmation and sends one delete while pending", async () => {
  let finish!: () => void;
  const pending = new Promise<void>(resolve => { finish = resolve; });
  const { dialog } = await openDelete(() => pending);
  expect(dialog).toHaveAccessibleDescription("This permanently removes the saved view Drills. This cannot be undone.");
  expect(writes()).toEqual([]);

  const confirm = within(dialog).getByRole("button", { name: "Delete view" });
  act(() => { fireEvent.click(confirm); fireEvent.click(confirm); });
  await waitFor(() => expect(confirm).toBeDisabled());
  expect(within(dialog).getByRole("button", { name: "Cancel" })).toBeDisabled();
  fireEvent.click(confirm);
  expect(writes()).toEqual([deletion]);

  await act(async () => { finish(); });
  expect(await screen.findByText("No personal views on this page. Save the current view to come back to it.")).toBeVisible();
  expect(writes()).toEqual([deletion]);
});

it("cancels deleting the saved view without sending a write", async () => {
  const { dialog } = await openDelete(async () => {});
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  await waitFor(() => expect(screen.queryByRole("dialog", { name: "Delete saved view?" })).toBeNull());
  expect(screen.getByRole("button", { name: "Delete Drills" })).toBeEnabled();
  expect(writes()).toEqual([]);
});

it.each<[number, string, string, string]>([
  [403, "permission_denied", "Only the owner may delete this view.", "Only the owner may delete this view."],
  [404, "not_found", "Not found.", "This item doesn't exist or you can't access it."],
])("shows saved view deletion refusal %s %s without Retry", async (status, code, detail, copy) => {
  const { client, dialog } = await openDelete(async () => { throw new StructuredApiError(status, { code, detail }); });
  fireEvent.click(within(dialog).getByRole("button", { name: "Delete view" }));
  expect(await screen.findByText(copy)).toBeVisible();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status, code });
  expect(writes()).toEqual([deletion]);
});

it("retries an outage for the same confirmed saved view", async () => {
  const remove = vi.fn<() => Promise<void>>().mockRejectedValueOnce(new StructuredApiError(503, {
    code: "service_unavailable", detail: "Saved views are temporarily unavailable.",
  })).mockResolvedValue(undefined);
  const { client, dialog } = await openDelete(remove);
  fireEvent.click(within(dialog).getByRole("button", { name: "Delete view" }));
  expect(await screen.findByText("Saved views are temporarily unavailable.")).toBeVisible();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 503, code: "service_unavailable" });
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("No personal views on this page. Save the current view to come back to it.")).toBeVisible();
  expect(writes()).toEqual([deletion, deletion]);
});
