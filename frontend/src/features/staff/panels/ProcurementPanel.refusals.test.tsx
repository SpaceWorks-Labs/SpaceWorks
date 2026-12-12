import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../../lib/api/errors";
import { ProcurementPanel } from "./ProcurementPanel";
import type { Makerspace } from "./shared";

// FLOW-LEND B2/B3 (decision 1153): the server refuses a status change on a purchase already moved to inventory, and a delete
// of a received purchase, with typed 409s. The to-buy screen says what to do next instead of showing the raw sentence.
const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: request, downloadStaffFile: vi.fn() }));
const space = { id: 7, slug: "forge", name: "Forge", enabled_features: [], enabled_modules: [] } as unknown as Makerspace;
const item = { id: 1, name: "Drill bits", kind: "hardware", status: "requested", quantity: 1, link: "", estimated_unit_cost: null, vendor_name: "", actual_unit_cost: null, receipts: [] };

function serve(refuse: (path: string, init?: RequestInit) => unknown) {
  request.mockImplementation(async (path: string, init?: RequestInit) => {
    if (init?.method === "PATCH" || init?.method === "DELETE") throw refuse(path, init);
    return path.includes("/to-buy/counts") ? { total: 1, status_counts: { requested: 1, approved: 0, ordered: 0, received: 0, cancelled: 0 } }
      : path.includes("/to-buy?") ? [item] : { count: 0, results: [] };
  });
}
function mount() {
  render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
    <ProcurementPanel makerspace={space} /></QueryClientProvider></MemoryRouter>);
}
beforeEach(() => { request.mockReset(); });

it("says a purchase already in inventory can't change status, and points to Inventory", async () => {
  serve(() => new StructuredApiError(409, { code: "purchase_moved_to_inventory", detail: "raw server sentence" }));
  mount();
  fireEvent.click(await screen.findByRole("button", { name: "Approve" }));
  expect(await screen.findByText(/already in inventory, so its status can't change\. To correct stock, adjust the item in Inventory/)).toBeInTheDocument();
  expect(screen.queryByText("raw server sentence")).not.toBeInTheDocument();
});

it("says a received purchase can't be deleted, inside the delete confirmation", async () => {
  serve(() => new StructuredApiError(409, { code: "purchase_received_cannot_delete", detail: "raw server sentence" }));
  mount();
  fireEvent.click(await screen.findByRole("button", { name: "Actions for Drill bits" }));
  fireEvent.click(await screen.findByRole("menuitem", { name: /^Delete/ }));
  fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Delete" }));
  expect((await screen.findAllByText(/received purchase is kept as a record/)).length).toBeGreaterThan(0);
  expect(screen.queryByText("raw server sentence")).not.toBeInTheDocument();
});
