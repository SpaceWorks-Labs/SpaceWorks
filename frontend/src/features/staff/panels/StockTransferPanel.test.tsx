import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { StockTransferPanel } from "./StockTransferPanel";
import type { Makerspace } from "./shared";
const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", () => ({ staffRequest: request }));
it("keeps transfer inputs and reason validation in the two-step dialog", async () => {
 request.mockImplementation(async (path, init) => init?.method === "POST" ? {} : { count: 0, results: path.includes("/inventory?") ? [{ id: 2, name: "Drill", available_quantity: 4 }] : [] });
 render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><StockTransferPanel makerspace={{ id: 7, name: "Forge" } as Makerspace} makerspaces={[]} isSuperadmin={false} canEditInventory /></QueryClientProvider>);
 fireEvent.click(screen.getAllByRole("button", { name: "New transfer" })[0]);
 expect(screen.getByLabelText("Source container")).toBeInTheDocument();
 expect(screen.queryByLabelText("Source makerspace")).not.toBeInTheDocument();
 fireEvent.click(screen.getByRole("button", { name: "Next" }));
 await screen.findByRole("option", { name: "Drill (4 available)" });
 fireEvent.change(screen.getByLabelText("Product for transfer line 1"), { target: { value: "2" } });
 fireEvent.click(screen.getByRole("button", { name: "Move stock" }));
 expect(screen.getByText("Reason is required.")).toBeInTheDocument();
 expect(request).not.toHaveBeenCalledWith(expect.anything(), expect.objectContaining({ method: "POST" }));
 fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "Restock the desk" } });
 fireEvent.click(screen.getByRole("button", { name: "Move stock" }));
 await waitFor(() => expect(request).toHaveBeenCalledWith("/admin/makerspace/7/stock-transfers", expect.objectContaining({ method: "POST", body: expect.stringContaining('"reason":"Restock the desk"') })));
});


it("hides the first makerspace's transfers while the second makerspace is loading", async () => {
  const forge = { id: 7, name: "Forge" } as Makerspace;
  const studio = { id: 8, name: "Studio" } as Makerspace;
  const transfer = { id: 30, makerspace: 7, source_container: null, destination_container: null,
    source_makerspace: 7, destination_makerspace: 7, reason: "Forge restock", status: "completed",
    created_at: "2026-12-01T00:00:00Z", lines: [{ id: 1, product: 2, asset: null, quantity: 4 }] };
  let finish!: (value: unknown) => void;
  request.mockImplementation(async (path: string) => {
    if (path.startsWith("/admin/makerspace/7/stock-transfers?")) return { count: 1, results: [transfer] };
    if (path.startsWith("/admin/makerspace/8/stock-transfers?")) return new Promise(resolve => { finish = resolve; });
    return { count: 0, results: [] };
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}>
    <StockTransferPanel makerspace={forge} makerspaces={[forge, studio]} isSuperadmin />
  </QueryClientProvider>);
  expect(await screen.findByText(/Forge restock/)).toBeVisible();
  fireEvent.change(screen.getByRole("combobox", { name: "Show transfers for makerspace" }), { target: { value: "8" } });
  expect(screen.queryByText(/Forge restock/)).toBeNull();
  await waitFor(() => expect(request).toHaveBeenCalledWith("/admin/makerspace/8/stock-transfers?page=1&page_size=24"));
  finish({ count: 0, results: [] });
  expect(await screen.findByText(/No transfers yet/)).toBeVisible();
});

it("reuses the submit key after a lost response for the same transfer", async () => {
  const bodies: { idempotency_key?: string }[] = [];
  request.mockImplementation(async (path, init) => {
    if (init?.method === "POST") {
      bodies.push(JSON.parse(init.body));
      if (bodies.length === 1) throw new Error("Transfer response timed out.");
      return {};
    }
    return { count: 0, results: path.includes("/inventory?") ? [{ id: 2, name: "Drill", available_quantity: 4 }] : [] };
  });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
    <StockTransferPanel makerspace={{ id: 7, name: "Forge" } as Makerspace} makerspaces={[]} isSuperadmin={false} canEditInventory />
  </QueryClientProvider>);
  fireEvent.click(screen.getAllByRole("button", { name: "New transfer" })[0]);
  fireEvent.click(screen.getByRole("button", { name: "Next" }));
  await screen.findByRole("option", { name: "Drill (4 available)" });
  fireEvent.change(screen.getByLabelText("Product for transfer line 1"), { target: { value: "2" } });
  fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "Restock" } });
  fireEvent.click(screen.getByRole("button", { name: "Move stock" }));
  await screen.findByText("Transfer response timed out.");
  fireEvent.click(screen.getByRole("button", { name: "Move stock" }));
  await waitFor(() => expect(bodies).toHaveLength(2));
  expect(bodies[0].idempotency_key).toMatch(/^[a-f0-9-]{36}$/);
  expect(bodies[1]).toEqual(bodies[0]);
});
