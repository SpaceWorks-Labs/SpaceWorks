import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { ProcurementPanel } from "./ProcurementPanel";
import type { Makerspace } from "./shared";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", () => ({ staffRequest: request, downloadStaffFile: vi.fn() }));
const space = { id: 7, slug: "forge", name: "Forge", enabled_features: [], enabled_modules: [] } as unknown as Makerspace;
const item = { id: 1, name: "Drill bits", kind: "hardware", status: "requested", quantity: 1, link: "", estimated_unit_cost: null, vendor_name: "", actual_unit_cost: null, receipts: [] };

beforeEach(() => {
  request.mockReset();
  request.mockImplementation(async (path: string) => path.includes("/to-buy/counts")
    ? { total: 250, status_counts: { requested: 230, approved: 20, ordered: 0, received: 0, cancelled: 0 } }
    : path.includes("/to-buy?") ? [item] : { count: 0, results: [] });
});

// UX-PRO-FIX-2 (DEEP-UX-4 follow-up 1): tab counts, server search and a note when rows are capped.
it("counts each stage, says when the list is capped and searches on the server", async () => {
  render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><ProcurementPanel makerspace={space} /></QueryClientProvider></MemoryRouter>);
  expect(await screen.findByText("Showing the newest 1 of 230. Search to find an older item.")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: /Approved/ })).toHaveTextContent("20");
  fireEvent.change(screen.getByRole("searchbox", { name: "Search items or vendors" }), { target: { value: "drill" } });
  await waitFor(() => expect(request).toHaveBeenCalledWith("/procurement/makerspace/7/to-buy?limit=200&status=requested&q=drill"));
  expect(request).toHaveBeenCalledWith("/procurement/makerspace/7/to-buy/counts?q=drill");
});
