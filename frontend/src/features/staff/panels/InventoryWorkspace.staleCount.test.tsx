/** screens-02a-r2 F1: a stock change refused as out of date shows the new counts and can be sent again. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../../lib/api/errors";
import { Inventory } from "./InventoryWorkspace";
import type { Makerspace } from "./shared";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest, downloadStaffFile: vi.fn() }));
vi.mock("../shelf/ShowOnShelf", () => ({ ShowOnShelf: () => null }));
vi.mock("../pricing/PriceOverrideCard", () => ({ PriceOverrideCard: () => null }));
vi.mock("../eligibility/ItemEligibility", () => ({ ItemEligibility: () => null }));

const space = { id: 7, slug: "forge", name: "Forge", enabled_features: [], enabled_modules: [] } as unknown as Makerspace;
const item = {
  id: 27, name: "Drill", description: "", tracking_mode: "quantity", category: null, total_quantity: 10, available_quantity: 9,
  issued_quantity: 0, reserved_quantity: 0, needs_fix_quantity: 1, damaged_quantity: 0, lost_quantity: 0, is_public: true,
  show_public_count: false, public_availability_mode: "status_only", public_self_checkout_enabled: false, is_archived: false,
  updated_at: "2026-10-10T10:00:00Z",
};
let current: typeof item;
/** The server compares each expected count with the item as it is now, like `check_expected_counts`. */
const answer = async (path: string, init?: RequestInit) => {
  if (init?.method === "POST") {
    const body = JSON.parse(String(init.body)) as Record<string, number>;
    if (body.expected_available !== current.available_quantity) throw new StructuredApiError(409, { code: "stale_count", detail: "Refresh and try again." });
    return current;
  }
  return path.includes("/inventory?") ? { count: 1, results: [current] } : { count: 0, results: [] };
};
const mount = (search = "") => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[`/admin/inventory${search}`]}>
    <Inventory makerspace={space} canEditInventory /></MemoryRouter></QueryClientProvider>);
  return client;
};
const sent = (end: string) => staffRequest.mock.calls.filter(([path, init]) => String(path).endsWith(end) && init?.method === "POST").map(([, init]) => JSON.parse(String(init.body)));
const changed = "The stock changed. The new numbers are shown; check and try again.";
beforeEach(() => { current = item; staffRequest.mockReset().mockImplementation(answer); });

it("sends a correction again with the new counts and keeps what was typed", async () => {
  mount("?item=27&itemTab=stock");
  fireEvent.change(await screen.findByLabelText("± Available"), { target: { value: "-2" } });
  fireEvent.change(screen.getByLabelText("Adjustment reason"), { target: { value: "Recount" } });
  current = { ...item, available_quantity: 7 };
  fireEvent.click(screen.getByRole("button", { name: "Apply adjustment" }));
  expect(await screen.findByText(changed)).toBeInTheDocument();
  expect(screen.getByLabelText("± Available")).toHaveValue(-2);
  fireEvent.click(screen.getByRole("button", { name: "Apply adjustment" }));
  await waitFor(() => expect(sent("/adjust-quantity").at(-1)).toMatchObject({ delta_available: -2, expected_available: 7 }));
  await waitFor(() => expect(screen.getByLabelText("± Available")).toHaveValue(0));
});

it("sends the counts first seen when the item is refetched while a correction is typed", async () => {
  const client = mount("?item=27&itemTab=stock");
  fireEvent.change(await screen.findByLabelText("± Available"), { target: { value: "-2" } });
  current = { ...item, available_quantity: 7 };
  await act(() => client.invalidateQueries({ queryKey: ["inventory", 7] }));
  fireEvent.change(screen.getByLabelText("Adjustment reason"), { target: { value: "Recount" } });
  fireEvent.click(screen.getByRole("button", { name: "Apply adjustment" }));
  await waitFor(() => expect(sent("/adjust-quantity")[0]).toMatchObject({ expected_available: 9 }));
  expect(await screen.findByText(changed)).toBeInTheDocument();
});

it("moves units to the repair shelf after showing the new count", async () => {
  mount();
  fireEvent.click(await screen.findByRole("button", { name: "Actions for Drill" }));
  fireEvent.click(await screen.findByRole("menuitem", { name: /repair shelf/i }));
  const dialog = await screen.findByRole("dialog", { name: "Move to repair shelf" });
  current = { ...item, available_quantity: 7 };
  const move = () => fireEvent.click(within(dialog).getByRole("button", { name: "Move to repair shelf" }));
  move();
  expect(await within(dialog).findByText(changed)).toBeInTheDocument();
  expect(within(dialog).getByText("Quantity (7 available)")).toBeInTheDocument();
  move();
  await waitFor(() => expect(sent("/needs-fix").at(-1)).toMatchObject({ action: "shelve", expected_available: 7 }));
});
