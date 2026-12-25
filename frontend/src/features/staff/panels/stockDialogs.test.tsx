/** screens-02a-r5: what every stock dialog does while its request runs (F1) and after its screen was left (F3). */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { type ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { clearToasts, toastStore } from "../../../components/ui/toastStore";
import { StructuredApiError } from "../../../lib/api/errors";
import { ShopStockDialog } from "../shop/ShopStockDialog";
import { StaffListContext } from "../StaffListContext";
import { ConsumablesPanel } from "./ConsumablesPanel";
import type { AdminProduct } from "./InventoryPanelShared";
import { Inventory } from "./InventoryWorkspace";
import { NeedsFixShelf } from "./NeedsFixShelf";
import type { Makerspace } from "./shared";
import { StockTransferPanel } from "./StockTransferPanel";
import { TrackingConversionDialog } from "./TrackingConversionDialog";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: request, downloadStaffFile: vi.fn() }));
vi.mock("../../../lib/api/sessionTokens", async original => ({ ...(await original<object>()), getSessionOwner: () => "1" }));
vi.mock("../../inventory/useIntakeScope", () => ({ useIntakeScope: () => ({ context: "person", owner: "1" }) }));
vi.mock("../../../lib/features", async original => ({ ...(await original<object>()), capabilityOn: () => true }));
vi.mock("../shelf/ShowOnShelf", () => ({ ShowOnShelf: () => null }));
vi.mock("../pricing/PriceOverrideCard", () => ({ PriceOverrideCard: () => null }));
vi.mock("../eligibility/ItemEligibility", () => ({ ItemEligibility: () => null }));

const space = { id: 7, slug: "forge", name: "Forge", enabled_features: [], enabled_modules: [] } as unknown as Makerspace;
const drill = { id: 27, name: "Drill", description: "", tracking_mode: "quantity", category: null, total_quantity: 10, available_quantity: 9,
  issued_quantity: 0, reserved_quantity: 0, needs_fix_quantity: 1, damaged_quantity: 0, lost_quantity: 0, is_public: true, show_public_count: false,
  public_availability_mode: "status_only", public_self_checkout_enabled: false, is_archived: false, updated_at: "2026-10-10T10:00:00Z" };
const solder = { source: "item", id: 1, name: "Solder", machine_id: null, machine_name: "", unit: "count", remaining: "9", threshold: null, status: "ok", open_to_buy_id: null };
let answer: { resolve: (value: unknown) => void; reject: (error: unknown) => void };
function resetRequests() {
  clearToasts();
  request.mockReset().mockImplementation((path: string, init?: RequestInit) => {
    if (init?.method === "POST") return new Promise((resolve, reject) => { answer = { resolve, reject }; });
    if (path.includes("equipment-sources")) return Promise.resolve({ count: 1, next: null, previous: null, results: [{ kind: "plan", id: 3, planned_quantity: 2, used_quantity: 0 }] });
    if (path.includes("/convert-tracking")) return Promise.resolve({ current: "quantity", target: "individual", units_to_create: 9, units_to_retire: 0, blockers: [] });
    if (path.includes("/inventory/needs-fix?") || path.includes("/inventory?")) return Promise.resolve({ count: 1, results: [drill] });
    if (path.includes("/consumables")) return Promise.resolve({ count: 1, next: null, previous: null, results: [solder] });
    return Promise.resolve({ count: 0, results: [] });
  });
}
beforeEach(resetRequests);
const closed = vi.fn();
const show = (ui: ReactElement) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
  <MemoryRouter><StaffListContext.Provider value={{ ownerName: "", canShare: false, actorId: 1, actions: ["edit_inventory"] }}>{ui}</StaffListContext.Provider></MemoryRouter>
</QueryClientProvider>);
const click = (name: string | RegExp) => fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name }));

async function moveToShelf() {
  const view = show(<Inventory makerspace={space} canEditInventory />);
  fireEvent.click(await screen.findByRole("button", { name: "Actions for Drill" }));
  fireEvent.click(await screen.findByRole("menuitem", { name: /repair shelf/i }));
  await screen.findByRole("dialog");
  click("Move to repair shelf");
  return view;
}
async function scrap() {
  const view = show(<NeedsFixShelf makerspace={space} />);
  fireEvent.click(await screen.findByRole("button", { name: "Actions for Drill" }));
  fireEvent.click(screen.getByRole("menuitem", { name: "Scrap…" }));
  click("Scrap");
  return view;
}
/** An unanswered use stays held for its space and item, so each case has a space of its own. */
const logUse = async (id: number) => {
  show(<ConsumablesPanel makerspace={{ ...space, id }} canEditInventory />);
  fireEvent.click(await screen.findByRole("button", { name: "Log use" }));
};

it.each<[string, () => Promise<unknown>]>([
  ["Move to repair shelf", moveToShelf],
  ["Scrap", scrap],
  ["Log use", async () => { await logUse(8); click("Log use"); }],
  ["Log use against a plan", async () => { await logUse(9); fireEvent.click(await screen.findByRole("button", { name: /Consumable plan/ })); click("Record linked use"); }],
  ["New transfer", async () => {
    show(<StockTransferPanel makerspace={space} makerspaces={[]} isSuperadmin={false} canEditInventory />);
    fireEvent.click(screen.getAllByRole("button", { name: "New transfer" })[0]);
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    await screen.findByRole("option", { name: "Drill (9 available)" });
    fireEvent.change(screen.getByLabelText("Product for transfer line 1"), { target: { value: "27" } });
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "Restock" } });
    click("Move stock");
  }],
  ["Change tracking", async () => {
    show(<TrackingConversionDialog product={drill as unknown as AdminProduct} makerspaceId={7} open onClose={closed} onConverted={() => {}} />);
    fireEvent.click(await screen.findByRole("button", { name: "Convert to individual units" }));
  }],
])("keeps the dialog \"%s\" open while its request runs", async (_name, send) => {
  closed.mockReset();
  await send();
  await waitFor(() => expect(request.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(1));
  await waitFor(() => expect(screen.getByRole("button", { name: /^Close/ })).toBeInTheDocument());
  fireEvent.keyDown(document, { key: "Escape" });
  fireEvent.click(screen.getByRole("button", { name: /^Close/ }));
  expect(screen.getAllByRole("dialog")).toHaveLength(1);
  expect(closed).not.toHaveBeenCalled();
});

it("keeps the shop stock dialog open while its request runs", () => {
  closed.mockReset();
  show(<ShopStockDialog target={{ variantId: 3, label: "Sticker", onHand: 4 }} mode="adjust" pending error={null} onClose={closed} onSubmit={() => {}} />);
  fireEvent.keyDown(document, { key: "Escape" });
  screen.getAllByRole("button", { name: /^Close/ }).forEach(button => fireEvent.click(button));
  expect(closed).not.toHaveBeenCalled();
});

it.each<[string, () => Promise<ReturnType<typeof show>>]>([["a move", moveToShelf], ["a scrap", scrap]])(
  "tells on the next screen that the answer to %s was lost, but never to the next person (screens-02a-r5 F3)", async (_name, send) => {
    for (const signedOut of [false, true]) {
      const view = await send();
      await waitFor(() => expect(request.mock.calls.some(([, init]) => init?.method === "POST")).toBe(true));
      view.unmount();
      if (signedOut) clearToasts();
      request.mockImplementation(async () => { throw new TypeError("Failed to fetch"); });
      await act(async () => { answer.reject(new TypeError("Failed to fetch")); await Promise.resolve(); });
      if (signedOut) await act(() => new Promise(resolve => setTimeout(resolve, 20)));
      else await waitFor(() => expect(toastStore.snapshot()).toHaveLength(1));
      expect(toastStore.snapshot().map(row => row.message)).toEqual(signedOut ? []
        : ["The answer for Drill was lost, so your change may already be saved. Look at the stock before you enter it again."]);
      if (!signedOut) resetRequests();
    }
  });

it("remembers a move that is still being sent after Back and coming back (screens-02a-r6 F1)", async () => {
  const posts = () => request.mock.calls.filter(([, init]) => init?.method === "POST").map(([, init]) => JSON.parse(String(init.body)));
  const view = await moveToShelf();
  await waitFor(() => expect(posts()).toHaveLength(1));
  view.unmount();
  const saved = { ...drill, available_quantity: 8, needs_fix_quantity: 2 };
  request.mockImplementation(async (path: string, init?: RequestInit) => {
    if (init?.method === "POST") throw new StructuredApiError(409, { code: "stale_count", detail: "Refresh and try again." });
    return path.includes("/inventory?") ? { count: 1, results: [saved] } : { count: 0, results: [] };
  });
  await moveToShelf();
  expect(await screen.findByText(/^Your earlier change to Drill was saved: Move 1 to the repair shelf\./)).toBeInTheDocument();
  expect(posts()[1]).toEqual(posts()[0]);
  expect(posts()[0]).toMatchObject({ expected_available: 9, expected_needs_fix: 1 });
});
