import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { StocktakePanel } from "./StocktakeSessionPanel";
import type { Makerspace } from "./shared";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest: request, downloadStaffFile: vi.fn() }));
const space = { id: 7, slug: "forge", name: "Forge", enabled_features: [], enabled_modules: [] } as unknown as Makerspace;
const row = (id: number, status: string, extra = {}) => ({ id, status, notes: `Count ${id}`, container: null, approval_required: true, ...extra });

function setup(props: { isSuperadmin?: boolean; canConfigure?: boolean } = {}, sessions: unknown[] = []) {
  request.mockImplementation(async (path: string, init?: { method?: string }) => {
    if (init?.method === "POST") return {};
    if (String(path).includes("/stocktakes")) return { count: sessions.length, results: sessions };
    return { count: 0, results: [] };
  });
  return render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <StocktakePanel makerspace={space} {...props} /></QueryClientProvider></MemoryRouter>);
}
beforeEach(() => { request.mockReset(); });

it("shows the empty state with a Start count action when there are no sessions", async () => {
  setup();
  expect(await screen.findByText(/No counts yet/)).toBeInTheDocument();
  expect(screen.getAllByRole("button", { name: "Start count" }).length).toBeGreaterThan(0);
});

it("offers Continue on a counting session and never Approve or Apply to a plain staff member", async () => {
  setup({}, [row(1, "counting"), row(2, "completed"), row(3, "approved")]);
  expect(await screen.findByRole("button", { name: "Continue" })).toBeInTheDocument();
  expect(screen.getAllByRole("button", { name: "Open count" })).toHaveLength(2);
  expect(screen.queryByRole("button", { name: "Approve" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Apply adjustments" })).not.toBeInTheDocument();
});

it("lets a superadmin approve a completed count and asks for confirmation before applying an approved one", async () => {
  setup({ isSuperadmin: true }, [row(2, "completed"), row(3, "approved")]);
  fireEvent.click(await screen.findByRole("button", { name: "Approve" }));
  await waitFor(() => expect(request).toHaveBeenCalledWith("/admin/stocktakes/2/approve", expect.objectContaining({ method: "POST" })));
  fireEvent.click(screen.getByRole("button", { name: "Apply adjustments" }));
  // Applying changes real inventory numbers: nothing is posted until the dialog is confirmed.
  expect(request).not.toHaveBeenCalledWith("/admin/stocktakes/3/apply-adjustments", expect.anything());
  // Decision 1121 (UI-EDIT-A): the confirm also says the change cannot be undone here.
  expect(await screen.findByText("Inventory numbers will change to match this approved count. This can't be undone here; a later count corrects any mistake.")).toBeInTheDocument();
});

it("lets a Space Manager approve and apply an undisciplined count", async () => {
  setup({ canConfigure: true }, [row(2, "completed", { variance_threshold: null }), row(3, "approved", { variance_threshold: null })]);
  expect(await screen.findByRole("button", { name: "Approve" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Apply adjustments" })).toBeInTheDocument();
});

it("shows a retryable error when the session list fails to load", async () => {
  request.mockImplementation(async (path: string) => { if (String(path).includes("/stocktakes")) throw new Error("boom"); return { count: 0, results: [] }; });
  render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <StocktakePanel makerspace={space} /></QueryClientProvider></MemoryRouter>);
  expect(await screen.findByText("Couldn't load stocktake sessions. Try again.")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
});

// UI-EDIT-A (decision 1121): starting a count can be backed out of without creating a session.
it("lets staff cancel the Start count dialog without creating a session", async () => {
  setup();
  fireEvent.click((await screen.findAllByRole("button", { name: "Start count" }))[0]);
  fireEvent.click(await screen.findByRole("button", { name: "Cancel" }));
  await waitFor(() => expect(screen.queryByRole("button", { name: "Start stocktake" })).not.toBeInTheDocument());
  expect(request).not.toHaveBeenCalledWith("/admin/makerspace/7/stocktakes", expect.objectContaining({ method: "POST" }));
});

it("does not show a failed Apply when Cancel count opens (screens-02a F21)", async () => {
  setup({ isSuperadmin: true }, [row(3, "approved")]);
  const answer = request.getMockImplementation()!;
  request.mockImplementation(async (path: string, init?: { method?: string }) => {
    if (path.endsWith("/apply-adjustments")) throw new Error("Stock moved since the count.");
    return path.endsWith("/stocktakes/3") ? row(3, "approved") : answer(path, init);
  });
  fireEvent.click(await screen.findByText("Count 3"));
  fireEvent.click(await screen.findByRole("button", { name: /Apply adjustments/ }));
  const apply = screen.getByRole("dialog");
  fireEvent.click(within(apply).getByRole("button", { name: "Apply adjustments" }));
  expect(await within(apply).findByText("Stock moved since the count.")).toBeInTheDocument();
  fireEvent.click(within(apply).getByRole("button", { name: "Cancel" }));
  fireEvent.click(screen.getByRole("button", { name: "More actions" }));
  fireEvent.click(screen.getByRole("menuitem", { name: /Cancel count/ }));
  expect(within(screen.getByRole("dialog")).queryByText("Stock moved since the count.")).toBeNull();
});

it("shows the applied count when the answer to applying it was lost (screens-02a-r4 F3)", async () => {
  let applied = false;
  request.mockImplementation(async (path: string, init?: { method?: string }) => {
    if (init?.method === "POST") { applied = true; throw new TypeError("Failed to fetch"); }
    const count = row(3, applied ? "applied" : "approved", { variance_threshold: null,
      lines: [{ id: 31, product: 1, asset: null, expected_quantity: 5, counted_quantity: 3, variance_quantity: -2, condition: "available", container: null, notes: "" }],
      not_applied_lines: applied ? [31] : [] });
    if (path === "/admin/stocktakes/3") return count;
    return path.includes("/stocktakes") ? { count: 1, results: [count] } : { count: 0, results: [] };
  });
  render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <StocktakePanel makerspace={space} canConfigure /></QueryClientProvider></MemoryRouter>);
  fireEvent.click(await screen.findByRole("button", { name: /^Apply adjustments/ }));
  fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Apply adjustments" }));
  expect(await screen.findByText("Not applied, count again")).toBeInTheDocument();
  expect(screen.queryByText("Failed to fetch")).not.toBeInTheDocument();
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

it("never shows a stored copy of a count that was applied from the list (screens-02a-r5 F4)", async () => {
  let applied = false;
  request.mockImplementation(async (path: string, init?: { method?: string }) => {
    if (init?.method === "POST") { applied = true; throw new TypeError("Failed to fetch"); }
    const count = row(3, applied ? "applied" : "approved", { variance_threshold: null,
      lines: [{ id: 31, product: 1, asset: null, expected_quantity: 5, counted_quantity: 3, variance_quantity: -2, condition: "available", container: null, notes: "" }],
      not_applied_lines: applied ? [31] : [] });
    if (path === "/admin/stocktakes/3") return count;
    return path.includes("/stocktakes") ? { count: 1, results: [count] } : { count: 0, results: [] };
  });
  render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 30_000 } } })}>
    <StocktakePanel makerspace={space} canConfigure /></QueryClientProvider></MemoryRouter>);
  fireEvent.click(await screen.findByText("Count 3"));
  expect(await screen.findByText("Counted so far")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /All counts/ }));
  fireEvent.click(await screen.findByRole("button", { name: /^Apply adjustments/ }));
  fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Apply adjustments" }));
  expect(await screen.findByText("Not applied, count again")).toBeInTheDocument();
});
