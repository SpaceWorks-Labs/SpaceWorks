import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { ProcurementPanel } from "./ProcurementPanel";
import { downloadStaffFile } from "../../../lib/api";
import type { Makerspace } from "./shared";
import { StructuredApiError } from "../../../lib/api/errors";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest: request, downloadStaffFile: vi.fn() }));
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

it("hides the Vendors action with inventory.vendors off", () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const show = (enabled_features: string[]) => <MemoryRouter><QueryClientProvider client={client}>
    <ProcurementPanel makerspace={{ ...space, enabled_features }} />
  </QueryClientProvider></MemoryRouter>;
  const view = render(show(["loans.enabled", "inventory.tobuy"]));
  expect(screen.getByRole("heading", { name: "To buy" })).toBeVisible();
  expect(screen.queryAllByRole("button", { name: "Vendors" })).toHaveLength(0);
  view.rerender(show(["loans.enabled", "inventory.tobuy", "inventory.vendors"]));
  expect(screen.getByRole("button", { name: "Vendors" })).toBeVisible();
});

it("shows separate received totals for USD and INR", async () => {
  const receipts = [
    { ...item, status: "received", name: "Drill bits", quantity: 2, actual_unit_cost: "20", actual_currency: "usd" },
    { ...item, id: 2, status: "received", name: "Solder", actual_unit_cost: "4000", actual_currency: "inr" },
  ];
  request.mockImplementation(async (path: string) => path.includes("/to-buy/counts")
    ? { total: 2, status_counts: { received: 2 } } : path.includes("/to-buy?") ? receipts : { results: [] });
  render(<MemoryRouter initialEntries={["/admin/to-buy?status=received"]}>
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <ProcurementPanel makerspace={space} />
    </QueryClientProvider>
  </MemoryRouter>);
  await screen.findByText("Drill bits ×2");
  const spent = screen.getByText("Spent (received)").parentElement;
  expect(spent).toHaveTextContent("$40.00 USD");
  expect(spent).toHaveTextContent("₹4,000.00 INR");
  expect(spent).not.toHaveTextContent(/4,040/);
});

it("rejects oversized quantities and retries a valid add with the original key", async () => {
  const read = request.getMockImplementation()!;
  const create = vi.fn()
    .mockRejectedValueOnce(new StructuredApiError(503, { code: "service_unavailable", detail: "Try again." }))
    .mockResolvedValue(item);
  request.mockImplementation((path, init) => init?.method === "POST" ? create(path, init) : read(path, init));
  render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
    <ProcurementPanel makerspace={space} /></QueryClientProvider></MemoryRouter>);
  fireEvent.click(await screen.findByRole("button", { name: "Add item" }));
  const form = within(await screen.findByRole("dialog"));
  fireEvent.change(form.getByLabelText("Item name"), { target: { value: "New solder" } });
  fireEvent.change(form.getByLabelText("Quantity"), { target: { value: "2147483648" } });
  expect(form.getByRole("button", { name: "Add" })).toBeDisabled();
  expect(create).not.toHaveBeenCalled();
  fireEvent.change(form.getByLabelText("Quantity"), { target: { value: "2" } });
  fireEvent.click(form.getByRole("button", { name: "Add" }));
  await form.findByText("Try again.");
  fireEvent.click(form.getByRole("button", { name: "Add" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(create).toHaveBeenCalledTimes(2);
  const [first, second] = create.mock.calls.map(([, init]) => new Headers(init.headers).get("Idempotency-Key"));
  expect(first).toMatch(/^[0-9a-f-]{36}$/);
  expect(second).toBe(first);
  expect(JSON.parse(String(create.mock.calls[0][1].body))).toMatchObject({ name: "New solder", quantity: 2 });
});

it("exports the searched list, not the whole stage (screens-02a F13)", async () => {
  render(<MemoryRouter initialEntries={["/admin/to-buy?q=drill"]}><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><ProcurementPanel makerspace={space} /></QueryClientProvider></MemoryRouter>);
  fireEvent.click(await screen.findByRole("button", { name: "More actions" }));
  fireEvent.click(screen.getByRole("menuitem", { name: "Export CSV" }));
  await waitFor(() => expect(downloadStaffFile).toHaveBeenCalled());
  const url = new URL(String(vi.mocked(downloadStaffFile).mock.calls[0][0]), "http://x");
  expect(url.searchParams.get("q")).toBe("drill");
  expect(url.searchParams.get("status")).toBe("requested");
});
