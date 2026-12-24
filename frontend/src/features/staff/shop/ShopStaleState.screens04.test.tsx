import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiError } from "../../../lib/api/errors";
import { PosMemberPicker } from "./PosMemberPicker";
import { PosScanInput, type TillItem } from "./PosScanInput";
import { formFromProduct, formProblem } from "./productDraft";
import { ShopCatalogue } from "./ShopCatalogue";
import { ShopEventOffers } from "./ShopEventOffers";
import { ShopOrderDetail } from "./ShopOrderDetail";
import { ShopProductForm } from "./ShopProductForm";
import { ShopVariantsEditor } from "./ShopVariantsEditor";
import { ShopSettingsForm } from "./ShopSettingsForm";
import { shopAccess } from "./shopAccess";
import { SHOP_SETTING_DEFAULTS } from "./shopSettingsFields";
import { listAllProducts, staffShopKeys } from "./staffShopApi";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

const wrap = (node: ReactNode, client = new QueryClient({ defaultOptions: { queries: { retry: false } } })) =>
  render(<QueryClientProvider client={client}><MemoryRouter>{node}</MemoryRouter></QueryClientProvider>);
const manage = shopAccess(["manage_shop"], false, { enabled_modules: ["shop"], enabled_features: [] });
const variant = { id: 11, name: "Standard", options: {}, sku: "PEN-1", price: "40.00", on_hand: 9, held: 0, available: 9, reorder_point: 3,
  linked_product_id: null, is_active: true, sort_order: 0, archived_at: null };
const product = { id: 1, name: "Pen", kind: "merch", image_url: "", archived_at: null, components: [], is_active: true, is_public: true, sort_order: 0, variants: [variant] };
const order = { id: 7, status: "held", buyer: null, buyer_name: "Asha", guest_name: "", currency: "inr", amount_due: "40.00", total: "40.00",
  subtotal: "40.00", discount_total: "0", tax_total: "0", payment_status: "none", lines: [], returns: [], pickup_requires_staff_confirmation: false,
  channel: "online", pickup_at: "space", close_reason: "" };

beforeEach(() => { staffRequest.mockReset(); });

describe("the order desk (F19, F24)", () => {
  const openPay = async () => fireEvent.click(await screen.findByRole("button", { name: "Take payment" }));

  it("an earlier refusal is gone when the payment dialog opens again", async () => {
    staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => {
      if (init?.method === "POST") throw apiError(409, { code: "cash_session_closed" });
      return order;
    });
    wrap(<ShopOrderDetail makerspaceId={4} orderId={7} access={manage} onBack={vi.fn()} />);
    await openPay();
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Record payment" }));
    expect(await screen.findByText("Open the cash drawer in Cash-up before taking cash.")).toBeVisible();
    fireEvent.click(within(screen.getByRole("dialog")).getAllByRole("button", { name: "Close" }).at(-1)!);
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await openPay();
    expect(await screen.findByRole("dialog")).toBeVisible();
    expect(screen.queryByText("Open the cash drawer in Cash-up before taking cash.")).toBeNull();
  });

  it("a payment being saved cannot be dismissed with Escape", async () => {
    staffRequest.mockImplementation((_path: string, init?: RequestInit) => init?.method === "POST" ? new Promise(() => undefined) : Promise.resolve(order));
    wrap(<ShopOrderDetail makerspaceId={4} orderId={7} access={manage} onBack={vi.fn()} />);
    await openPay();
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "Record payment" }));
    await within(dialog).findByRole("button", { name: /Working/ });
    fireEvent.keyDown(dialog, { key: "Escape" });
    expect(screen.getByRole("dialog")).toBeVisible();
  });

  it("recording a payment makes a receipt opened earlier out of date", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const access = shopAccess(["manage_shop"], false, { enabled_modules: ["shop"], enabled_features: ["shop.receipts"] });
    staffRequest.mockImplementation(async (path: string, init?: RequestInit) => path.endsWith("/receipt/")
      ? { order_id: 7, space_name: "Lab", document_title: "Receipt", currency: "inr", lines: [], subtotal: "40", discount_total: "0", tax_total: "0", total: "40",
        paid: false, method: "", notes: [] }
      : init?.method === "POST" ? { ...order, status: "paid", amount_due: "0" } : order);
    wrap(<ShopOrderDetail makerspaceId={4} orderId={7} access={access} onBack={vi.fn()} />, client);
    await screen.findByRole("button", { name: "Take payment" });
    await client.fetchQuery({ queryKey: staffShopKeys.receipt(4, 7), queryFn: () => Promise.resolve({ paid: false }) });
    await openPay();
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Record payment" }));
    await waitFor(() => expect(client.getQueryState(staffShopKeys.receipt(4, 7))?.isInvalidated).toBe(true));
  });
});

describe("results end with the next edit (F24)", () => {
  it("event merch: ticking another item removes the saved message", async () => {
    staffRequest.mockImplementation(async (path: string, init?: RequestInit) => init?.method === "PUT" ? JSON.parse(String(init.body))
      : path.includes("event-offers") ? [{ id: 41, title: "Fair", starts_at: "2026-12-01T10:00:00Z", status: "published", variant_ids: [] }]
        : { count: 1, next: null, previous: null, results: [product] });
    wrap(<ShopEventOffers makerspaceId={4} />);
    fireEvent.click(await screen.findByRole("checkbox", { name: "Pen" }));
    fireEvent.click(screen.getByRole("button", { name: "Save event merch" }));
    expect(await screen.findByText("Event merch saved.")).toBeVisible();
    fireEvent.click(screen.getByRole("checkbox", { name: "Pen" }));
    await waitFor(() => expect(screen.queryByText("Event merch saved.")).toBeNull());
  });

  it("product form: typing after a save removes Saved", async () => {
    staffRequest.mockImplementation(async (path: string) => path.endsWith("/settings/") ? { currency: "inr" }
      : path.includes("/eligibility") ? { count: 0, next: null, results: [] } : product);
    wrap(<ShopProductForm makerspaceId={4} productId={1} access={manage} onDone={vi.fn()} />);
    fireEvent.click(await screen.findByRole("button", { name: "Save changes" }));
    expect(await screen.findByText("Saved.")).toBeVisible();
    fireEvent.change(screen.getByRole("textbox", { name: "Description" }), { target: { value: "Blue" } });
    await waitFor(() => expect(screen.queryByText("Saved.")).toBeNull());
  });
});

describe("an emptied number box is not zero (F24)", () => {
  it("shop settings refuse the empty box instead of saving 0", async () => {
    staffRequest.mockImplementation(async (path: string) => path === "/admin/makerspaces/7/shop/settings/" ? { ...SHOP_SETTING_DEFAULTS }
      : path.endsWith("/effective") ? { modules: [{ module: "shop", space_manager: false, grant_id: null, keys: Object.keys(SHOP_SETTING_DEFAULTS)
        .map(key => ({ key: `shop_${key}`, editable: true, locked: false, via: "fixed_exception", code: null, lock_note: "" })) }] }
        : { domain: "shop", editable: true, settings: {}, setting_permissions: {}, features: [] });
    wrap(<ShopSettingsForm makerspaceId={7} />);
    const days = await screen.findByLabelText("Returns window (days)");
    await waitFor(() => expect(days).toBeEnabled());
    fireEvent.change(days, { target: { value: "" } });
    expect(days).toHaveValue(null);
    expect(screen.getByRole("alert")).toHaveTextContent("Returns window (days) must be a whole number between 0 and 365.");
  });

  it("variants pass on an empty box, and the product cannot be saved with one", () => {
    const change = vi.fn();
    const form = formFromProduct(product as never);
    render(<ShopVariantsEditor rows={form.variants} onChange={change} onArchive={vi.fn()} linkConsumables={false} showReorder />);
    fireEvent.change(screen.getByLabelText("Reorder at"), { target: { value: "" } });
    const variants = change.mock.calls[0][0];
    expect(variants[0].reorder_point).toBeNaN();
    expect(formProblem(form)).toBe("");
    expect(formProblem({ ...form, variants })).toBe('"Reorder at" must be a whole number, 0 or more.');
    expect(formProblem({ ...form, sort_order: Number.NaN })).toBe("Display order must be a whole number.");
  });
});

describe("the till (F25)", () => {
  const item = (label: string, available: number): TillItem => ({ variantId: 1, label, sku: "PEN-1", price: "40.00", available, max: null });

  it("Enter does not add a sold-out match and says why", () => {
    const add = vi.fn();
    render(<PosScanInput items={[item("Pen", 0)]} currency="inr" onAdd={add} />);
    const input = screen.getByLabelText("Scan or type an item");
    fireEvent.change(input, { target: { value: "PEN-1" } });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(add).not.toHaveBeenCalled();
    expect(screen.getByRole("status")).toHaveTextContent("Pen is sold out, so it was not added.");
  });

  it("shows prices in the space's currency, at the till and in the catalogue", async () => {
    render(<PosScanInput items={[item("Pen", 3), { ...item("Pencil", 3), variantId: 2 }]} currency="inr" onAdd={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Scan or type an item"), { target: { value: "pen" } });
    expect(screen.getAllByText(/₹\s?40\.00/)).toHaveLength(2);
    staffRequest.mockImplementation(async (path: string) => path.endsWith("/settings/") ? { currency: "eur" } : { count: 1, next: null, results: [product] });
    wrap(<ShopCatalogue makerspaceId={4} access={manage} />);
    expect(await screen.findByText(/€\s?40\.00/)).toBeVisible();
  });

  it("reads every catalogue page, however many there are", async () => {
    staffRequest.mockImplementation(async (path: string) => {
      const page = Number(new URLSearchParams(path.split("?")[1]).get("page"));
      return { count: 45, next: page < 45 ? "more" : null, results: [{ ...product, id: page }] };
    });
    expect(await listAllProducts(4)).toHaveLength(45);
  });

  it("looks a member up once per pause and says when the list is cut", async () => {
    staffRequest.mockResolvedValue(Array.from({ length: 10 }, (_, index) => ({ id: index, name: `Asha ${index}` })));
    wrap(<PosMemberPicker makerspaceId={4} member={null} onChange={vi.fn()} />);
    const box = screen.getByPlaceholderText("Name or username");
    for (const value of ["as", "ash", "asha"]) fireEvent.change(box, { target: { value } });
    expect(await screen.findByRole("button", { name: "Asha 9" })).toBeVisible();
    expect(staffRequest).toHaveBeenCalledTimes(1);
    expect(screen.getByText("Only the first 10 matches are shown. Type more of the name to narrow them.")).toBeVisible();
  });
});
