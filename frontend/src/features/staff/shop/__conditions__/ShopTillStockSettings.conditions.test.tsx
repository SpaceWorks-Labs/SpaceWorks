import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiError } from "../../../../lib/api/errors";
import { ShopPos } from "../ShopPos";
import { ShopReceipt } from "../ShopReceipt";
import { ShopSettingsForm } from "../ShopSettingsForm";
import { ShopStock } from "../ShopStock";
import { shopAccess } from "../shopAccess";
import { SHOP_SETTING_DEFAULTS } from "../shopSettingsFields";

// Decisions 1121-1123: the till, receipt, stock and settings screens in each state, with typed refusals in words.
const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));

const wrap = (node: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>{node}</QueryClientProvider>);
const never = () => new Promise(() => undefined);
const hits = (suffix: string, method?: string) => staffRequest.mock.calls.filter(([path, init]) => String(path).includes(suffix) && (method ? init?.method === method : true));
beforeEach(() => { staffRequest.mockReset(); });

const variant = (id: number, name: string, sku: string) => ({ id, name, options: {}, sku, price: "40.00", on_hand: 9, held: 1, reorder_point: 3, linked_product_id: null,
  is_active: true, sort_order: 0, archived_at: null, available: 8 });
const products = { count: 1, next: null, previous: null, results: [{ id: 1, name: "Pen", kind: "merch", image_url: "", archived_at: null, created_at: "", updated_at: "",
  components: [], is_active: true, variants: [variant(11, "Standard", "PEN-1")] }] };

describe("the till (ShopPos)", () => {
  const quote = { currency: "inr", lines: [{ variant_id: 11, label: "Pen", quantity: "1", unit_amount: "40.00", discount: "0", net: "40.00", tax_rate_bps: null, tax: null }],
    subtotal: "40.00", discount_total: "0", total: "40.00", tax_total: "0", amount_due: "40.00", tax_inclusive: true, discount_name: "", digest: "d1" };
  const access = shopAccess(["sell_shop"], false, { enabled_modules: ["shop"], enabled_features: [] });
  const serve = (sale: () => unknown) => staffRequest.mockImplementation(async (path: string) => {
    if (path.includes("/products/")) return products;
    if (path.endsWith("/pos/quote/")) return quote;
    return sale();
  });
  const sellOnePen = async () => {
    wrap(<ShopPos makerspaceId={4} access={access} />);
    const input = await screen.findByLabelText("Scan or type an item");
    await waitFor(() => expect(input).toBeEnabled());
    fireEvent.change(input, { target: { value: "PEN-1" } });
    fireEvent.keyDown(input, { key: "Enter" });
    await waitFor(() => { expect(screen.getByRole("button", { name: "Sell" })).toBeEnabled(); expect(screen.getByRole("button", { name: "Sell" })).not.toHaveAttribute("aria-disabled"); });
    fireEvent.click(screen.getByRole("button", { name: "Sell" }));
  };
  it("the empty basket says so and cannot be sold", async () => {
    serve(() => ({}));
    wrap(<ShopPos makerspaceId={4} access={access} />);
    expect(await screen.findByText("The basket is empty.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Sell" })).toBeDisabled();
  });
  it("a sale in flight is guarded: the button is busy and the basket cannot be cleared", async () => {
    serve(() => never());
    await sellOnePen();
    expect(await screen.findByRole("button", { name: /Recording sale/ })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Clear the basket" })).toBeDisabled();
    expect(hits("/pos/sale/", "POST")).toHaveLength(1);
  });
  it("changed prices refuse the sale in plain words and the basket is priced again", async () => {
    serve(() => { throw apiError(409, { code: "price_changed" }); });
    await sellOnePen();
    expect(await screen.findByText("Prices changed. The basket has been re-priced; check the total and sell again.")).toBeVisible();
    await waitFor(() => expect(hits("/pos/quote/").length).toBeGreaterThan(1));
  });
  it("a closed cash drawer refusal names the next step and the basket stays", async () => {
    serve(() => { throw apiError(409, { code: "cash_session_closed" }); });
    await sellOnePen();
    expect(await screen.findByText("Open the cash drawer in Cash-up before taking cash.")).toBeVisible();
    expect(screen.getByRole("list", { name: "Basket" })).toBeVisible();
  });
});

describe("the receipt (ShopReceipt)", () => {
  const receipt = { order_id: 77, space_name: "Lab", supplier_gstin: "", document_number: "R-7", document_title: "Receipt", issued_at: "2026-11-04T10:00:00Z", buyer_name: "Asha",
    pickup_code: "K7Q2", channel: "pos", currency: "inr", lines: [], subtotal: "100.00", discount_total: "0", tax_total: "0", total: "100.00", status: "collected", paid: true, method: "cash", notes: [] };
  it("emailing is guarded while it sends, and says it was sent", async () => {
    let done: (value: unknown) => void = () => undefined;
    staffRequest.mockImplementation((_path: string, init?: RequestInit) => init?.method === "POST" ? new Promise(resolve => { done = resolve; }) : Promise.resolve(receipt));
    wrap(<ShopReceipt makerspaceId={4} orderId={77} onBack={vi.fn()} />);
    fireEvent.click(await screen.findByRole("button", { name: "Send receipt" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /Sending/ })).toBeDisabled());
    expect(hits("/receipt/", "POST")).toHaveLength(1);
    // The server says whether it really went out (backend-B23 r2 F2).
    done({ sent: true });
    expect(await screen.findByText("Receipt sent.")).toBeVisible();
  });
  it("a refused email shows the sentence and the typed address stays", async () => {
    staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => { if (init?.method === "POST") throw apiError(400, { detail: "That email address is not valid." }); return receipt; });
    wrap(<ShopReceipt makerspaceId={4} orderId={77} onBack={vi.fn()} />);
    fireEvent.change(await screen.findByLabelText("Email"), { target: { value: "bad@x.test" } });
    fireEvent.click(screen.getByRole("button", { name: "Send receipt" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("That email address is not valid.");
    expect(screen.getByLabelText("Email")).toHaveValue("bad@x.test");
  });
});

describe("stock (ShopStock)", () => {
  const manage = shopAccess(["manage_shop"], false, { enabled_modules: ["shop"], enabled_features: [] });
  const view = shopAccess(["view_shop"], false, { enabled_modules: ["shop"], enabled_features: [] });
  const serve = (move?: () => unknown) => staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => init?.method === "POST" ? (move ? move() : {}) : products);
  it("a viewer sees the counts and History but no Restock or Adjust", async () => {
    serve();
    wrap(<ShopStock makerspaceId={4} access={view} />);
    expect(await screen.findByRole("button", { name: "Stock history for Pen" })).toBeVisible();
    expect(screen.queryByRole("button", { name: "Restock Pen" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Adjust Pen" })).toBeNull();
  });
  it("a restock needs a positive whole number, is sent once, and the stock list is fetched again", async () => {
    let done: (value: unknown) => void = () => undefined;
    serve(() => new Promise(resolve => { done = resolve; }));
    wrap(<ShopStock makerspaceId={4} access={manage} />);
    fireEvent.click(await screen.findByRole("button", { name: "Restock Pen" }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText("How many arrived"), { target: { value: "0" } });
    expect(within(dialog).getByRole("button", { name: "Record" })).toBeDisabled();
    fireEvent.change(within(dialog).getByLabelText("How many arrived"), { target: { value: "5" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Record" }));
    await waitFor(() => expect(within(dialog).getByRole("button", { name: /Saving/ })).toBeDisabled());
    expect(JSON.parse(String(hits("/stock/", "POST")[0][1].body))).toEqual({ kind: "restock", quantity: 5, reason: "" });
    const before = staffRequest.mock.calls.filter(([, init]) => !init?.method).length;
    done({});
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await waitFor(() => expect(staffRequest.mock.calls.filter(([, init]) => !init?.method).length).toBeGreaterThan(before));
  });
  it("an adjustment needs a reason, and a refusal shows the sentence in the dialog with the count kept", async () => {
    serve(() => { throw apiError(409, { detail: "Stock cannot go below what is held for orders." }); });
    wrap(<ShopStock makerspaceId={4} access={manage} />);
    fireEvent.click(await screen.findByRole("button", { name: "Adjust Pen" }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(within(dialog).getByRole("radio", { name: "Damaged" }));
    fireEvent.change(within(dialog).getByLabelText("How many to take out"), { target: { value: "9" } });
    expect(within(dialog).getByRole("button", { name: "Record" })).toBeDisabled();
    fireEvent.change(within(dialog).getByLabelText("Reason"), { target: { value: "Dropped" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Record" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("Stock cannot go below what is held for orders.");
    expect(within(dialog).getByLabelText("How many to take out")).toHaveValue(9);
  });
});

describe("shop settings (ShopSettingsForm)", () => {
  const settingsPath = "/admin/makerspaces/7/shop/settings/";
  const effectivePath = "/admin/makerspace/7/settings-authority/effective";
  const permission = (key: string) => ({ key, editable: true, locked: false, via: "fixed_exception", code: null, lock_note: "" });
  const serve = (patch: () => unknown) => staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
    if (path === settingsPath) return init?.method === "PATCH" ? patch() : { ...SHOP_SETTING_DEFAULTS };
    if (path === effectivePath) return { modules: [{ module: "shop", space_manager: false, grant_id: null, keys: Object.keys(SHOP_SETTING_DEFAULTS).map(key => permission(`shop_${key}`)) }] };
    if (path.endsWith("/domain-settings/shop")) return { domain: "shop", editable: true, settings: {}, setting_permissions: {}, features: [] };
    return {};
  });
  const edit = async () => {
    wrap(<ShopSettingsForm makerspaceId={7} />);
    fireEvent.change(await screen.findByLabelText("Pickup note"), { target: { value: "Desk by the door" } });
    await waitFor(() => { expect(screen.getByRole("button", { name: "Save settings" })).toBeEnabled(); expect(screen.getByRole("button", { name: "Save settings" })).not.toHaveAttribute("aria-disabled"); });
    fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
  };
  it("a refused save names the rule in words, keeps the typed note, and re-reads who may edit", async () => {
    serve(() => { throw apiError(403, { code: "setting_not_delegated" }); });
    await edit();
    expect(await screen.findByText("Only the Space Manager can change these shop settings here.")).toBeVisible();
    expect(screen.getByLabelText("Pickup note")).toHaveValue("Desk by the door");
    await waitFor(() => expect(hits("settings-authority/effective").length).toBeGreaterThan(1));
  });
  it("a save in flight is guarded and sends only the changed field", async () => {
    serve(() => never());
    await edit();
    await waitFor(() => expect(screen.getByRole("button", { name: /Saving/ })).toBeDisabled());
    const sent = hits(settingsPath, "PATCH");
    expect(sent).toHaveLength(1);
    expect(JSON.parse(String(sent[0][1].body))).toEqual({ pickup_note: "Desk by the door" });
  });
});
