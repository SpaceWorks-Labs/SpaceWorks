/** line-web-04b r6: stock and purchase boxes. Empty and unreadable text is refused with a message, never saved as 1 or "no cost". */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { Categories } from "./panels/Categories";
import { Inventory } from "./panels/InventoryWorkspace";
import { MarkBoughtDialog } from "./panels/MarkBoughtDialog";
import { ProcurementPanel } from "./panels/ProcurementPanel";
import type { ToBuyItem } from "./panels/ProcurementPanelRows";
import { ScannerUnknownCode } from "./panels/ScannerUnknownCode";
import { StocktakeDiscipline } from "./panels/StocktakeDiscipline";
import type { Makerspace } from "./panels/shared";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...(await original<object>()), staffRequest, downloadStaffFile: vi.fn() }));
vi.mock("./shelf/ShowOnShelf", () => ({ ShowOnShelf: () => null }));
vi.mock("./pricing/PriceOverrideCard", () => ({ PriceOverrideCard: () => null }));
vi.mock("./eligibility/ItemEligibility", () => ({ ItemEligibility: () => null }));

const space = { id: 7, slug: "forge", name: "Forge", enabled_features: [], enabled_modules: ["procurement"] } as unknown as Makerspace;
const drill = {
  id: 27, name: "Drill", description: "", tracking_mode: "quantity", category: null, total_quantity: 10, available_quantity: 9,
  issued_quantity: 0, reserved_quantity: 0, needs_fix_quantity: 1, damaged_quantity: 0, lost_quantity: 0, is_public: true,
  show_public_count: false, public_availability_mode: "status_only", public_self_checkout_enabled: false, is_archived: false, updated_at: "2026-10-10T10:00:00Z",
};
const bits = { id: 1, name: "Drill bits", kind: "hardware", status: "requested", quantity: 1, link: "", estimated_unit_cost: null, vendor_name: "", actual_unit_cost: "4.50", actual_currency: "USD", receipts: [] };
let currency = "usd";
const wrap = (ui: ReactElement) => render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>{ui}</QueryClientProvider></MemoryRouter>);
const writes = () => staffRequest.mock.calls.filter(([, init]) => init?.method).map(([, init]) => JSON.parse(String(init.body)));
const type = (box: HTMLElement, value: string) => fireEvent.change(box, { target: { value } });
/** What the browser reports for text such as "1e" in a number box: an empty value with `badInput`. */
function unreadable(box: HTMLElement) {
  type(box, "7");
  Object.defineProperty(box, "validity", { configurable: true, value: { badInput: true } });
  type(box, "");
}

beforeEach(() => {
  currency = "usd";
  staffRequest.mockReset().mockImplementation(async (path: string, init?: RequestInit) => init?.method ? {}
    : path.endsWith("/profile") ? { default_currency: currency }
    : path.endsWith("/stocktake-policy") ? { blind_default: false, variance_threshold: 2 }
    : path.endsWith("/categories") ? [{ id: 3, name: "Tools", slug: "tools", display_order: 4, icon: "", product_count: 0 }]
    : path.includes("/to-buy/counts") ? { total: 1, status_counts: { requested: 1, approved: 0, ordered: 0, received: 0, cancelled: 0 } }
    : path.includes("/to-buy?") ? [bits]
    : path.includes("/inventory?") ? { count: 1, results: [drill] } : { count: 0, results: [] });
});

it("scanned new item: an emptied quantity adds no stock and says so", async () => {
  wrap(<ScannerUnknownCode makerspace={space} value="EXT-1" canCreate onLinked={vi.fn()} onCancel={vi.fn()} />);
  fireEvent.click(screen.getByRole("button", { name: "Create new item" }));
  type(screen.getByLabelText("Item name"), "Driver");
  type(screen.getByLabelText("Quantity"), "");
  expect(screen.getByText("Enter a number.")).toBeInTheDocument();
  fireEvent.submit(screen.getByLabelText("Quantity").closest("form")!);
  expect(screen.getByRole("button", { name: "Save item and link code" })).toBeDisabled();
  expect(writes()).toEqual([]);
});

it("repair shelf: an emptied or part count moves nothing, a whole count moves exactly that", async () => {
  wrap(<Inventory makerspace={space} canEditInventory />);
  fireEvent.click(await screen.findByRole("button", { name: /Actions for Drill/ }));
  fireEvent.click(await screen.findByRole("menuitem", { name: /to fix|repair/i }));
  const dialog = await screen.findByRole("dialog");
  const box = within(dialog).getByRole("spinbutton");
  const move = within(dialog).getByRole("button", { name: /^Move/ });
  for (const text of ["", "1.5", "10"]) { type(box, text); expect(move).toBeDisabled(); fireEvent.click(move); }
  expect(writes()).toEqual([]);
  type(box, "3"); fireEvent.click(move);
  await waitFor(() => expect(writes()).toMatchObject([{ action: "shelve", quantity: 3 }]));
});

it("count policy: unreadable text is refused, while an emptied box still means approval for every count", async () => {
  wrap(<StocktakeDiscipline makerspaceId={7} />);
  const box = await screen.findByLabelText(/Variance units allowed/);
  await waitFor(() => expect(box).toHaveValue(2));
  unreadable(box);
  expect(await screen.findByText("Enter a whole number.")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Save changes" })).toBeDisabled();
  Object.defineProperty(box, "validity", { configurable: true, value: { badInput: false } });
  type(box, "3"); type(box, "");
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  await waitFor(() => expect(writes()).toEqual([{ variance_threshold: null }]));
});

it("category order: an emptied saved order is refused and unreadable text never becomes the default", async () => {
  wrap(<Categories makerspace={space} />);
  fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
  type(screen.getByLabelText("Order for Tools"), "");
  expect(screen.getByText("Enter a number.")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
  type(screen.getByLabelText("Order for Tools"), "0");
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(writes()).toMatchObject([{ display_order: 0 }]));
});

it("shopping list: an unreadable cost is refused beside its box, never saved as no cost", async () => {
  wrap(<ProcurementPanel makerspace={space} />);
  fireEvent.click((await screen.findAllByRole("button", { name: /Add item|Add to/ }))[0]);
  const dialog = await screen.findByRole("dialog");
  type(within(dialog).getByLabelText(/name/i), "Clamp");
  unreadable(within(dialog).getByLabelText(/Estimated/));
  const save = within(dialog).getByRole("button", { name: /^Add/ });
  expect(save).toBeDisabled();
  expect(within(dialog).getByText(/without a thousands separator/)).toBeInTheDocument();
  expect(writes()).toEqual([]);
});

it("shopping list row: an unreadable actual cost does not clear the saved one", async () => {
  wrap(<ProcurementPanel makerspace={space} />);
  fireEvent.click(await screen.findByRole("button", { name: "Actions for Drill bits" }));
  fireEvent.click(await screen.findByRole("menuitem", { name: "Edit" }));
  unreadable(await screen.findByLabelText("Actual unit cost for Drill bits"));
  const save = await screen.findByRole("button", { name: "Save changes" });
  expect(save).toBeDisabled();
  expect(writes()).toEqual([]);
});

it.each([["usd", "1.000", false], ["usd", "1,250", false], ["kwd", "1.250", true], ["usd", "12,50", true]])("mark bought in %s: %s is accepted only when it has one meaning", async (code, text, ok) => {
  currency = code;
  wrap(<MarkBoughtDialog item={{ ...bits, vendor: null, source_consumable: null } as unknown as ToBuyItem} makerspaceId={7} vendorsEnabled={false} onClose={vi.fn()} onDone={vi.fn()} />);
  await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspace/7/profile"));
  type(screen.getByLabelText("Amount paid"), text);
  const submit = screen.getByRole("button", { name: "Mark bought" });
  if (ok) { await waitFor(() => expect(submit).toBeEnabled()); fireEvent.click(submit); await waitFor(() => expect(writes()).toMatchObject([{ amount: text.replace(",", ".") }])); }
  else { expect(submit).toBeDisabled(); expect(screen.getByText(/without a thousands separator/)).toBeInTheDocument(); }
});
