import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../../lib/api/errors";
import { Inventory } from "./InventoryWorkspace";
import type { Makerspace } from "./shared";
import { isUsable } from "../../../test/controls";

const { staffRequest, downloadStaffFile } = vi.hoisted(() => ({ staffRequest: vi.fn(), downloadStaffFile: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest, downloadStaffFile }));
vi.mock("../shelf/ShowOnShelf", () => ({ ShowOnShelf: () => null }));
vi.mock("../pricing/PriceOverrideCard", () => ({ PriceOverrideCard: () => null }));
vi.mock("../eligibility/ItemEligibility", () => ({ ItemEligibility: () => null }));

const space = { id: 7, slug: "forge", name: "Forge", enabled_features: [], enabled_modules: [] } as unknown as Makerspace;
const item = {
  id: 27, name: "Drill", description: "A drill", tracking_mode: "quantity", category: 3, total_quantity: 10, available_quantity: 4,
  issued_quantity: 2, reserved_quantity: 3, needs_fix_quantity: 1, damaged_quantity: 0, lost_quantity: 0, is_public: true,
  show_public_count: false, public_availability_mode: "status_only", public_self_checkout_enabled: true, is_archived: false,
  updated_at: "2026-10-10T10:00:00Z",
};
const latest = { ...item, public_self_checkout_enabled: false, updated_at: "2026-10-10T10:30:00Z" };
const mount = (search = "") => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[`/admin/inventory${search}`]}>
    <Inventory makerspace={space} canEditInventory />
  </MemoryRouter></QueryClientProvider>);
  return { client, invalidate };
};
let current: typeof item;
let full: boolean;
let writeError: StructuredApiError | undefined;
beforeEach(() => {
  current = item;
  full = false;
  writeError = undefined;
  staffRequest.mockReset();
  downloadStaffFile.mockReset();
  staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
    if (init?.method === "PATCH") {
      if (writeError) throw writeError;
      const patch = JSON.parse(String(init.body));
      current = { ...current, ...patch };
      if ("is_archived" in patch) full = !patch.is_archived;
      return current;
    }
    if (init?.method === "POST" && path.endsWith("/inventory")) { full = true; return current; }
    if (path.endsWith("/allowances")) {
      return { rows: [{ key: "products", label: "Items", unit: "count", limit: 10, level: full ? "limit" : "ok" }] };
    }
    if (path.includes("/inventory?")) {
      const archived = new URL(path, "https://example.test").searchParams.get("archived");
      const visible = archived === "all" || archived === String(current.is_archived);
      return { count: Number(visible), results: visible ? [current] : [] };
    }
    return { count: 0, results: [] };
  });
});

it("sends only the edited description and the opening timestamp after a concurrent QR change", async () => {
  const { invalidate } = mount("?item=27");
  await screen.findByLabelText("Description");
  current = latest;
  writeError = new StructuredApiError(409, { code: "stale_inventory_version" });
  fireEvent.change(screen.getByLabelText("Description"), { target: { value: "Corrected description" } });
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  expect(await screen.findByText(/Someone changed this while you were editing/)).toBeVisible();
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["inventory", 7] });
  expect(staffRequest).toHaveBeenCalledWith("/admin/inventory/27", { method: "PATCH",
    body: JSON.stringify({ description: "Corrected description", expected_updated_at: item.updated_at }) });
  expect(screen.getByRole("button", { name: "Save changes" })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "Discard" }));
  expect(screen.getByLabelText("Self checkout")).not.toBeChecked();
});

it("rechecks the allowance after archiving and restoring an item", async () => {
  full = true;
  current = { ...item, issued_quantity: 0, reserved_quantity: 0 };
  const { invalidate } = mount();
  const addButton = () => within(screen.getByRole("heading", { name: "Inventory", level: 1 }).closest("header")!)
    .getByRole("button", { name: /Add item/ });
  await screen.findByRole("button", { name: "Drill" });
  // At the allowance, Add item is blocked with its reason: focusable (aria-disabled), not the disabled attribute.
  await waitFor(() => expect(addButton()).toHaveAttribute("aria-disabled", "true"));
  fireEvent.click(screen.getByRole("button", { name: "Actions for Drill" }));
  fireEvent.click(screen.getByRole("menuitem", { name: /Archive/ }));
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Archive" }));
  await waitFor(() => expect(isUsable(addButton())).toBe(true));
  fireEvent.click(screen.getByRole("link", { name: "Archived" }));
  fireEvent.click(await screen.findByRole("button", { name: "Restore" }));
  await waitFor(() => expect(addButton()).toHaveAttribute("aria-disabled", "true"));
  expect(invalidate.mock.calls.filter(([filter]) => filter?.queryKey?.[0] === "staff-allowances"))
    .toEqual([[{ queryKey: ["staff-allowances", 7] }], [{ queryKey: ["staff-allowances", 7] }]]);
});

it("invalidates the allowance when creating an item", async () => {
  const { invalidate } = mount();
  await screen.findByRole("button", { name: "Drill" });
  fireEvent.click(screen.getByRole("button", { name: "Add item" }));
  fireEvent.change(screen.getByLabelText("Name"), { target: { value: "A new item" } });
  fireEvent.click(screen.getByRole("button", { name: "Add item" }));
  await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["staff-allowances", 7] }));
});

it("exports the current category and item filters", async () => {
  mount("?category=3&id=27");
  await screen.findByRole("button", { name: "Drill" });
  fireEvent.click(screen.getByRole("button", { name: "Export" }));
  fireEvent.click(screen.getByRole("menuitem", { name: "Export CSV" }));
  await waitFor(() => expect(downloadStaffFile).toHaveBeenCalledWith(
    "/admin/makerspace/7/inventory/export?format=csv&archived=false&q=&category=3&id=27", "inventory-forge.csv",
  ));
});

it("names the item and reason when the bulk QR change is refused", async () => {
  writeError = new StructuredApiError(409, { code: "qr_change_blocked", detail: "Archive blocks this QR setting." });
  mount();
  fireEvent.click(await screen.findByRole("checkbox", { name: "Select Drill" }));
  // persona-fx-lending F15: the field is self-checkout, so the bar says so ("Enable/Disable QR" before).
  fireEvent.click(screen.getByRole("button", { name: "Stop self-checkout" }));
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Stop" }));
  expect(await screen.findByText("Drill — Archive blocks this QR setting.")).toBeVisible();
  expect(screen.getByText("0 of 1 item updated. 1 failed.")).toBeVisible();
});

it("names each row checkbox after the item (line-web-01-r2 F5)", async () => {
  mount();
  expect(await screen.findByRole("checkbox", { name: "Select Drill" })).toBeInTheDocument();
});

it("labels the bulk self-checkout actions by what they change (persona-fx-lending F15)", async () => {
  mount();
  fireEvent.click(await screen.findByRole("checkbox", { name: "Select Drill" }));
  expect(screen.getByRole("button", { name: "Allow self-checkout" })).toBeVisible();
  expect(screen.queryByRole("button", { name: "Enable QR" })).toBeNull();
});

it("adds the selected items to a label batch in one call (persona-fx-lending F6)", async () => {
  const qrSpace = { ...space, enabled_modules: ["qr_print_batches"] } as unknown as Makerspace;
  const base = staffRequest.getMockImplementation()!;
  staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
    if (path === "/admin/makerspace/7/qr-print-batches") return { results: [{ id: 5, title: "Shelf labels", status: "draft" }] };
    if (path === "/admin/qr-print-batches/5/items/bulk") return { added: 1, skipped: [] };
    return base(path, init);
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/admin/inventory"]}>
    <Inventory makerspace={qrSpace} canEditInventory />
  </MemoryRouter></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("checkbox", { name: "Select Drill" }));
  fireEvent.click(screen.getByRole("button", { name: "Add to label batch" }));
  const dialog = await screen.findByRole("dialog");
  await within(dialog).findByRole("option", { name: "Shelf labels" });
  fireEvent.click(within(dialog).getByRole("button", { name: "Add labels" }));
  await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/qr-print-batches/5/items/bulk",
    { method: "POST", body: JSON.stringify({ product_ids: [27] }) }));
  expect(staffRequest.mock.calls.filter(([path]) => String(path).includes("/items"))).toHaveLength(1);
});

const patchBody = () => JSON.parse(String(staffRequest.mock.calls.filter(([, init]) => init?.method === "PATCH").at(-1)![1].body));
/** The server's stock correction: it moves the version, and carries whatever else changed on the item. */
function answerAdjust(extra: object = {}) {
  const base = staffRequest.getMockImplementation()!;
  staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
    if (!path.endsWith("/adjust-quantity")) return base(path, init);
    current = { ...current, ...extra, available_quantity: 5, total_quantity: 11, updated_at: "2026-10-10T10:20:00Z" };
    return current;
  });
}
async function editNameThenAdjust() {
  mount("?item=27");
  fireEvent.change(await screen.findByLabelText("Name"), { target: { value: "Drill XL" } });
  fireEvent.click(screen.getByRole("link", { name: "Stock" }));
  fireEvent.change(await screen.findByLabelText("Adjustment reason"), { target: { value: "Found one" } });
  fireEvent.click(screen.getByRole("button", { name: /adjustment/i }));
  await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/inventory/27/adjust-quantity", expect.anything()));
  fireEvent.click(screen.getByRole("link", { name: "Details" }));
  expect(await screen.findByLabelText("Name")).toHaveValue("Drill XL");
}

it("saves an open edit after the person's own stock correction (screens-02a F2)", async () => {
  answerAdjust();
  await editNameThenAdjust();
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  await waitFor(() => expect(patchBody()).toEqual({ name: "Drill XL", expected_updated_at: "2026-10-10T10:20:00Z" }));
});

it("still sends the old version when someone else changed the same field", async () => {
  answerAdjust({ name: "Hammer drill" });
  await editNameThenAdjust();
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  await waitFor(() => expect(patchBody()).toEqual({ name: "Drill XL", expected_updated_at: item.updated_at }));
});

it("sorts the best stocked items first for Available first (screens-02a F4)", async () => {
  mount();
  fireEvent.change(await screen.findByLabelText(/Sort/), { target: { value: screen.getByRole<HTMLOptionElement>("option", { name: "Available first" }).value } });
  await waitFor(() => expect(staffRequest.mock.calls.some(([path]) => String(path).includes("ordering=-available_quantity"))).toBe(true));
});
