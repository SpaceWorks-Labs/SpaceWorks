/** UX-B 1.0.0 (decisions 1091/1092): inventory conversion and edit flows under each condition.
 *  Field report reproduced in code: before this pass the edit drawer offered a "Tracking mode" select whose
 *  change went out in the item PATCH. The pre-1091 server flipped the mode without creating units (an
 *  "individual" item with zero units, which nobody could issue or count); the 1091 server refuses that PATCH
 *  with 409 `use_conversion_action`. The drawer now never sends `tracking_mode` and converts through
 *  `convert-tracking` instead, which these tests pin. */
import { useState } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { apiError } from "../../../lib/api/errors";
import { InventoryItemDetail } from "./InventoryItemDetail";
import { InventoryItemFields } from "./InventoryItemFields";
import { Inventory } from "./Inventory";
import { emptyAdjust, emptyForm, formFromProduct, payloadFromForm, type AdminProduct } from "./InventoryPanelShared";
import type { Makerspace } from "./shared";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest: request, downloadStaffFile: vi.fn() }));
const space = { id: 7, slug: "forge", name: "Forge", enabled_features: [], enabled_modules: ["staff_admin", "asset_units"] } as unknown as Makerspace;
const product = { id: 27, name: "Drill", description: "", tracking_mode: "quantity", category: null, total_quantity: 20, available_quantity: 20,
  issued_quantity: 0, damaged_quantity: 0, lost_quantity: 0, reserved_quantity: 0, needs_fix_quantity: 0, storage_location: "", is_public: true,
  show_public_count: false, public_availability_mode: "status_only", public_self_checkout_enabled: false, is_archived: false } as AdminProduct;
const preview = (over = {}) => ({ current: "quantity", target: "individual", units_to_create: 20, units_to_retire: 0, blockers: [], allowed: true, ...over });
const wrap = (node: React.ReactNode, client = new QueryClient({ defaultOptions: { queries: { retry: false } } })) =>
  render(<MemoryRouter initialEntries={["/admin/inventory?item=27"]}><QueryClientProvider client={client}>{node}</QueryClientProvider></MemoryRouter>);

function Detail({ canEdit = true, onConverted = vi.fn(), item = product, makerspace = space }: {
  canEdit?: boolean; onConverted?: (p: AdminProduct) => void; item?: AdminProduct; makerspace?: Makerspace;
}) {
  const [form, setForm] = useState(formFromProduct(item));
  const [adjustForm, setAdjustForm] = useState(emptyAdjust);
  return <InventoryItemDetail product={item} makerspace={makerspace} canViewAudit={false} kitEnabled={false} form={form} setForm={setForm} categories={[]}
    onClose={() => {}} pending={false} onSave={() => {}} onArchive={() => {}} adjustForm={adjustForm} setAdjustForm={setAdjustForm}
    adjustPending={false} onAdjust={() => {}} invalidate={() => {}} canEdit={canEdit} onConverted={onConverted} />;
}
const convertCalls = () => request.mock.calls.filter(([path, init]) => String(path).endsWith("/convert-tracking") && init?.method === "POST");

beforeEach(() => {
  request.mockReset();
  request.mockImplementation(async (path: string) => String(path).endsWith("/convert-tracking") ? preview() : { count: 0, results: [] });
});

describe("field report: changing a count item to individual", () => {
  it("never sends tracking_mode in an item PATCH (the refused or unit-less path)", () => {
    expect(payloadFromForm({ ...formFromProduct(product), tracking_mode: "individual" }, false)).not.toHaveProperty("tracking_mode");
    expect(payloadFromForm({ ...emptyForm, name: "New", tracking_mode: "individual" }, true)).toMatchObject({ tracking_mode: "individual" });
  });
  it("offers no editable mode select on an existing item, only the explicit conversion", () => {
    wrap(<Detail />);
    expect(screen.queryByRole("combobox", { name: "Tracking mode" })).not.toBeInTheDocument();
    expect(screen.getByText("Count: one shared quantity for identical parts.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Change to individual units…" })).toBeInTheDocument();
  });
  it("keeps the mode select when creating an item", () => {
    render(<InventoryItemFields form={emptyForm} setForm={() => {}} categories={[]} includeQuantities />);
    expect(screen.getByRole("combobox", { name: "Tracking mode" })).toBeInTheDocument();
  });
});

describe("conversion dialog conditions", () => {
  it("shows units to create and that it cannot be undone before confirm, then converts once", async () => {
    const onConverted = vi.fn();
    let resolve: (value: unknown) => void = () => {};
    request.mockImplementation((_path: string, init?: RequestInit) => init?.method === "POST" ? new Promise(r => { resolve = r; }) : Promise.resolve(preview()));
    wrap(<Detail onConverted={onConverted} />);
    fireEvent.click(screen.getByRole("button", { name: "Change to individual units…" }));
    const dialog = await screen.findByRole("dialog", { name: "Change how Drill is tracked" });
    expect(await within(dialog).findByText("20 units will be created, each ready for its own QR label.")).toBeInTheDocument();
    expect(within(dialog).getByText(/This can't be undone/)).toBeInTheDocument();
    expect(within(dialog).getByText(/recorded in the audit log/)).toBeInTheDocument();
    const confirm = within(dialog).getByRole("button", { name: "Convert to individual units" });
    fireEvent.click(confirm);
    expect(await within(dialog).findByRole("button", { name: "Converting…" })).toBeDisabled();
    fireEvent.click(within(dialog).getByRole("button", { name: "Converting…" }));
    expect(convertCalls()).toHaveLength(1);
    expect(JSON.parse(String(convertCalls()[0][1].body))).toEqual({ target: "individual" });
    resolve({ ...product, tracking_mode: "individual" });
    await waitFor(() => expect(onConverted).toHaveBeenCalledWith(expect.objectContaining({ tracking_mode: "individual" })));
  });
  it("names every blocker and offers no live confirm while something is out", async () => {
    request.mockImplementation(async () => preview({ allowed: false, blockers: [
      { code: "issued", detail: "3 unit(s) are out on loan or issued.", count: 3 }, { code: "open_stocktake", detail: "1 stocktake(s) in progress count this item.", count: 1 }] }));
    wrap(<Detail />);
    fireEvent.click(screen.getByRole("button", { name: "Change to individual units…" }));
    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText("3 units are out on loan.")).toBeInTheDocument();
    expect(within(alert).getByText("1 stocktake in progress counts this item.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Convert to individual units" })).toBeDisabled();
  });
  it("shows the blockers a 409 names when something changed after the preview", async () => {
    request.mockImplementation(async (_path: string, init?: RequestInit) => {
      if (init?.method === "POST") throw apiError(409, { code: "conversion_blocked", detail: "Resolve these first", blockers: [{ code: "open_request", detail: "1 open request(s) include this item.", count: 1 }] });
      return preview();
    });
    wrap(<Detail />);
    fireEvent.click(screen.getByRole("button", { name: "Change to individual units…" }));
    fireEvent.click(await screen.findByRole("button", { name: "Convert to individual units" }));
    expect(await screen.findByText("1 open request includes this item.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Convert to individual units" })).toBeDisabled();
  });
  it("explains a 403 on the check without a Retry and without a confirm", async () => {
    request.mockImplementation(async () => { throw apiError(403, { detail: "You do not have permission to perform this action." }); });
    wrap(<Detail />);
    fireEvent.click(screen.getByRole("button", { name: "Change to individual units…" }));
    expect(await screen.findByText("You don't have permission to change inventory in this space.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Convert/ })).not.toBeInTheDocument();
  });
  it("offers Retry after a server failure and recovers", async () => {
    let fail = true;
    request.mockImplementation(async () => { if (fail) throw apiError(503, {}); return preview(); });
    wrap(<Detail />);
    fireEvent.click(screen.getByRole("button", { name: "Change to individual units…" }));
    // Every read fails here, so the item behind the dialog offers its own Retry too: press the dialog's.
    const dialog = within(await screen.findByRole("dialog", { name: "Change how Drill is tracked" }));
    expect(await dialog.findByText("Couldn't load the conversion check. Try again.")).toBeInTheDocument();
    fail = false;
    fireEvent.click(dialog.getByRole("button", { name: "Retry" }));
    expect(await screen.findByRole("button", { name: "Convert to individual units" })).toBeEnabled();
  });
  it("words the individual → count direction with the units retired and QR revoked", async () => {
    request.mockImplementation(async () => preview({ current: "individual", target: "quantity", units_to_create: 0, units_to_retire: 4 }));
    wrap(<Detail item={{ ...product, tracking_mode: "individual", total_quantity: 4, available_quantity: 4 }} />);
    fireEvent.click(screen.getByRole("button", { name: "Change to a count…" }));
    expect(await screen.findByText("4 units will be retired and their QR codes revoked; the count becomes 4.")).toBeInTheDocument();
  });
});

describe("edit matrix by permission (decision 1092)", () => {
  it("a viewer without edit_inventory sees read-only fields and no dead controls", () => {
    wrap(<Detail canEdit={false} />);
    expect(screen.getByRole("note")).toHaveTextContent("Changing it needs the Edit inventory permission");
    expect(screen.getByLabelText("Name")).toBeDisabled();
    expect(screen.queryByRole("button", { name: /Change to/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Archive/ })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("link", { name: "Stock" }));
    expect(screen.queryByRole("heading", { name: "Adjust quantities" })).not.toBeInTheDocument();
  });
  it("an editor sees conversion, archive and quantity adjustment", () => {
    wrap(<Detail />);
    expect(screen.getByRole("button", { name: /^Archive/ })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("link", { name: "Stock" }));
    expect(screen.getByRole("heading", { name: "Adjust quantities" })).toBeInTheDocument();
  });
  it.each([[false, 0], [true, 1]])("the inventory list offers Add item only to an editor (edit=%s)", async (canEditInventory, addCount) => {
    request.mockImplementation(async (path: string) => String(path).includes("/inventory?") ? { count: 1, results: [product] } : { count: 0, results: [] });
    wrap(<Inventory makerspace={space} canEditInventory={canEditInventory} />);
    expect(await screen.findAllByText("Drill")).not.toHaveLength(0);
    expect(screen.queryAllByRole("button", { name: "Add item" })).toHaveLength(addCount);
  });
});

describe("public availability editor", () => {
  it("disables Show count unless the item is public and set to Exact count", () => {
    render(<InventoryItemFields form={{ ...emptyForm, public_availability_mode: "status_only" }} setForm={() => {}} categories={[]} />);
    expect(screen.getByRole("checkbox", { name: "Show count" })).toBeDisabled();
    expect(screen.getByText("Show count applies only to a public item set to Exact count.")).toBeInTheDocument();
  });
  it("warns that Exact count without Show count shows members a status only", () => {
    render(<InventoryItemFields form={{ ...emptyForm, public_availability_mode: "exact_count", show_public_count: false }} setForm={() => {}} categories={[]} />);
    expect(screen.getByRole("checkbox", { name: "Show count" })).toBeEnabled();
    expect(screen.getByText(/Count hidden: members see only a status/)).toBeInTheDocument();
  });
  it("places a 400 on the field it belongs to", () => {
    render(<InventoryItemFields form={emptyForm} setForm={() => {}} categories={[]} includeQuantities fieldErrors={{ name: "An item with this name already exists." }} />);
    expect(screen.getByText("An item with this name already exists.")).toBeInTheDocument();
  });
});

describe("INV-FLOWS contract conditions", () => {
  it("an individual item offers no count adjustment and says its stock follows its units", () => {
    wrap(<Detail item={{ ...product, tracking_mode: "individual" }} />);
    fireEvent.click(screen.getByRole("link", { name: "Stock" }));
    expect(screen.queryByRole("heading", { name: "Adjust quantities" })).not.toBeInTheDocument();
    expect(screen.getByText(/stock follows its units/)).toBeInTheDocument();
  });
  it("the create form asks individual items for units to create, keeping available equal to total", () => {
    const setForm = vi.fn();
    render(<InventoryItemFields form={{ ...emptyForm, tracking_mode: "individual", total_quantity: "3", available_quantity: "3" }} setForm={setForm} categories={[]} includeQuantities />);
    expect(screen.queryByLabelText("Available quantity")).toBeNull();
    fireEvent.change(screen.getByLabelText("Units to create"), { target: { value: "5" } });
    const next = setForm.mock.calls[0][0]({ ...emptyForm, tracking_mode: "individual" });
    expect(next).toMatchObject({ total_quantity: "5", available_quantity: "5" });
  });
  it("explains a switched-off Asset units area instead of a raw not-found", async () => {
    request.mockImplementation(async () => { throw apiError(404, { detail: "Not found.", code: "module_disabled", module: "asset_units" }); });
    wrap(<Detail />);
    fireEvent.click(screen.getByRole("button", { name: "Change to individual units…" }));
    expect(await screen.findByText(/Individual units need the Asset units area/)).toBeInTheDocument();
  });
  it("a stale view (already_target_mode) shows the server's sentence and refreshes", async () => {
    request.mockImplementation(async (_path: string, init?: RequestInit) => {
      if (init?.method === "POST") throw apiError(409, { code: "already_target_mode", detail: "This item is already tracked that way.", blockers: [] });
      return preview();
    });
    wrap(<Detail />);
    fireEvent.click(screen.getByRole("button", { name: "Change to individual units…" }));
    fireEvent.click(await screen.findByRole("button", { name: "Convert to individual units" }));
    expect(await screen.findByText("This item is already tracked that way. The page has been refreshed.")).toBeInTheDocument();
  });
});

it("offers the inventory item price override only while charges.pricing is on", async () => {
  const path = "/admin/makerspace/7/pricing/overrides/inventory_product/27";
  request.mockImplementation(async (url: string) => url === path
    ? { currency: "inr", editable: false, components: [{ component: "deposit", label: "Refundable deposit", mode: "inherit", effective_amount: "200.00", effective_source: "default", unit: "item" }] }
    : { count: 0, results: [] });
  const showPricing = (on: boolean) => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const makerspace = { ...space, enabled_modules: [...space.enabled_modules!, "request_workflow"],
      enabled_features: ["charges.enabled", "charges.loans", ...(on ? ["charges.pricing"] : [])] };
    client.setQueryData(["staff", "makerspaces"], [makerspace]);
    return wrap(<Detail makerspace={makerspace} />, client);
  };
  const off = showPricing(false);
  expect(screen.getByRole("dialog", { name: "Drill" })).toBeVisible();
  expect(screen.queryByRole("heading", { name: "Price" })).toBeNull();
  expect(request).not.toHaveBeenCalledWith(path);
  off.unmount();
  showPricing(true);
  expect(await screen.findByRole("heading", { name: "Price" })).toBeVisible();
  expect(request).toHaveBeenCalledWith(path);
});

describe("asset_units gates on inventory detail", () => {
  const off = { ...space, enabled_modules: ["staff_admin"] };

  it("hides conversion to individual with asset_units off", () => {
    const view = wrap(<Detail makerspace={off} />);
    expect(screen.getByRole("dialog", { name: "Drill" })).toBeVisible();
    expect(screen.queryAllByRole("button", { name: /^Change to individual units/ })).toHaveLength(0);
    view.unmount();
    wrap(<Detail />);
    expect(screen.getByRole("button", { name: /^Change to individual units/ })).toBeVisible();
  });

  it.each(["Stock", "QR & assets"])("hides the unit list on %s with asset_units off", (name) => {
    const item = { ...product, tracking_mode: "individual" };
    const view = wrap(<Detail item={item} makerspace={off} />);
    expect(screen.getByRole("button", { name: /^Change to a count/ })).toBeVisible();
    fireEvent.click(screen.getByRole("link", { name }));
    expect(screen.queryAllByRole("heading", { name: "Individual assets" })).toHaveLength(0);
    expect(request.mock.calls.some(([path]) => String(path).includes("/assets?"))).toBe(false);
    view.unmount();
    wrap(<Detail item={item} />);
    fireEvent.click(screen.getByRole("link", { name }));
    expect(screen.getByRole("heading", { name: "Individual assets" })).toBeVisible();
  });
});
