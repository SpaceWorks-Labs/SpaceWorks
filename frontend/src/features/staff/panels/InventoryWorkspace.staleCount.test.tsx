/** screens-02a-r2 F1: a stock change refused as out of date shows the new counts and can be sent again. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { Link, MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { clearToasts } from "../../../components/ui/toastStore";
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
const clamp = { ...item, id: 28, name: "Clamp", available_quantity: 4, total_quantity: 5 };
let current: typeof item;
/** The server compares each expected count with the item as it is now, like `check_expected_counts`. */
const answer = async (path: string, init?: RequestInit) => {
  if (init?.method === "POST") {
    const body = JSON.parse(String(init.body)) as Record<string, number>;
    if (body.expected_available !== current.available_quantity) throw new StructuredApiError(409, { code: "stale_count", detail: "Refresh and try again." });
    return current;
  }
  if (path.includes("id=28")) return { count: 1, results: [clamp] };
  return path.includes("/inventory?") ? { count: 2, results: [current, clamp] } : { count: 0, results: [] };
};
const mount = (search = "") => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[`/admin/inventory${search}`]}>
    <Link to="/admin/inventory?item=28&itemTab=stock">Go to Clamp</Link><Inventory makerspace={space} canEditInventory /></MemoryRouter></QueryClientProvider>);
  return client;
};
const sent = (end: string) => staffRequest.mock.calls.filter(([path, init]) => String(path).endsWith(end) && init?.method === "POST").map(([, init]) => JSON.parse(String(init.body)));
const changed = "The stock changed. The new numbers are shown; check and try again.";
// A lost change stays held for the session, so every case starts a new one.
beforeEach(() => { clearToasts(); current = item; staffRequest.mockReset().mockImplementation(answer); });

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

/** The server saves the write, but its answer is lost. `then` is the stock the next read finds. */
const loseAnswer = (then: typeof item, reads: "on" | "off" = "on") => {
  let lost = false;
  staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
    if (init?.method === "POST" && !lost) { lost = true; current = then; throw new TypeError("Failed to fetch"); }
    if (lost && reads === "off" && path.includes("id=27")) throw new TypeError("Failed to fetch");
    return answer(path, init);
  });
};
async function correctByTwo() {
  mount("?item=27&itemTab=stock");
  fireEvent.change(await screen.findByLabelText("± Available"), { target: { value: "-2" } });
  fireEvent.change(screen.getByLabelText("Adjustment reason"), { target: { value: "Recount" } });
}
const apply = () => fireEvent.click(screen.getByRole("button", { name: "Apply adjustment" }));

it("clears a correction whose answer was lost when the stock shows it was saved (screens-02a-r3 F1)", async () => {
  await correctByTwo();
  loseAnswer({ ...item, available_quantity: 7 });
  apply();
  await waitFor(() => expect(screen.getByLabelText("± Available")).toHaveValue(0));
  expect(sent("/adjust-quantity")).toHaveLength(1);
  expect(screen.queryByText("Failed to fetch")).not.toBeInTheDocument();
});

it("asks to look first when the stock cannot tell whether the correction was saved (screens-02a-r3 F1)", async () => {
  await correctByTwo();
  loseAnswer({ ...item, available_quantity: 6 });
  apply();
  expect(await screen.findByText(/^The answer for Drill was lost\. Before: 9 available.*Now: 6 available.*check before you enter it again\.$/)).toBeInTheDocument();
  expect(screen.getByLabelText("± Available")).toHaveValue(0);
});

it("repeats a correction with the counts of the first press while the stock cannot be read (screens-02a-r3 F1)", async () => {
  await correctByTwo();
  loseAnswer({ ...item, available_quantity: 7 }, "off");
  apply();
  expect(await screen.findByText(/it will not be booked twice/)).toBeInTheDocument();
  staffRequest.mockImplementation(answer);
  apply();
  await waitFor(() => expect(screen.getByLabelText("± Available")).toHaveValue(0));
  expect(sent("/adjust-quantity").map(body => body.expected_available)).toEqual([9, 9]);
});

it("empties the amount of a move to the repair shelf that may be saved (screens-02a-r3 F1)", async () => {
  mount();
  fireEvent.click(await screen.findByRole("button", { name: "Actions for Drill" }));
  fireEvent.click(await screen.findByRole("menuitem", { name: /repair shelf/i }));
  const dialog = await screen.findByRole("dialog", { name: "Move to repair shelf" });
  loseAnswer({ ...item, available_quantity: 6 });
  fireEvent.click(within(dialog).getByRole("button", { name: "Move to repair shelf" }));
  expect(await within(dialog).findByText(/check before you enter it again/)).toBeInTheDocument();
  expect(within(dialog).getByRole("spinbutton")).toHaveValue(null);
  expect(within(dialog).getByRole("button", { name: "Move to repair shelf" })).toBeDisabled();
});

/** Opens Clamp the way a link or the Back button does: only the address changes. */
const openClamp = async () => {
  fireEvent.click(screen.getByRole("link", { name: "Go to Clamp" }));
  await waitFor(() => expect(screen.getByRole("dialog", { name: /Clamp/ })).toBeInTheDocument());
};

it("never shows the lost answer of one item on the next one (screens-02a-r4 F1)", async () => {
  await correctByTwo();
  loseAnswer({ ...item, available_quantity: 6 });
  apply();
  expect(await screen.findByText(/^The answer for Drill was lost/)).toBeInTheDocument();
  await openClamp();
  await waitFor(() => expect(screen.queryByText(/The answer for Drill was lost/)).not.toBeInTheDocument());
  expect(screen.getByLabelText("± Available")).toHaveValue(0);
});

it("keeps what is typed for the next item when a slow answer arrives (screens-02a-r4 F1)", async () => {
  await correctByTwo();
  let release: (value: unknown) => void = () => {};
  staffRequest.mockImplementation((path: string, init?: RequestInit) => init?.method === "POST" ? new Promise(resolve => { release = resolve; }) : answer(path, init));
  apply();
  await waitFor(() => expect(sent("/adjust-quantity")).toHaveLength(1));
  await openClamp();
  fireEvent.change(screen.getByLabelText("± Available"), { target: { value: "3" } });
  await act(async () => { release({ ...item, available_quantity: 7 }); });
  expect(screen.getByLabelText("± Available")).toHaveValue(3);
  expect(screen.getByRole("dialog", { name: /Clamp/ })).toBeInTheDocument();
});
