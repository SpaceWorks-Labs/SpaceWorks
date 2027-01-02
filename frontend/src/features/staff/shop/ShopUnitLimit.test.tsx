// unit-scope-wider-2 (decision 2304): the shop's screens do not offer what the server refuses a role limited to one unit.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { formFromProduct } from "./productDraft";
import { shopAccess } from "./shopAccess";
import { ShopCashUp } from "./ShopCashUp";
import { ShopOrderDetail } from "./ShopOrderDetail";
import { ShopPanel } from "./ShopPanel";
import { ShopProductFields } from "./ShopProductFields";
import { ShopVariantsEditor } from "./ShopVariantsEditor";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async () => ({ ...(await vi.importActual<object>("../../../lib/api")), staffRequest }));

const wrap = (node: ReactNode, path = "/admin/shop") => render(<MemoryRouter initialEntries={[path]}>
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider></MemoryRouter>);
const closing = { id: 5, status: "closing", currency: "inr", opening_float: "500.00", opened_by: 1, opened_at: "2026-11-04T09:00:00Z",
  counted_cash: "735.00", expected_cash: "740.00", variance: "-5.00", note: "", closed_by: 1, closing_at: null, confirmed_by: null, closed_at: null };
let limited = false;
const asked = (part: string) => staffRequest.mock.calls.filter(([path]) => String(path).includes(part)).length;

beforeEach(() => {
  staffRequest.mockReset();
  staffRequest.mockImplementation(async (path: string) => {
    if (path.includes("/settings-authority/effective")) return { modules: [{ module: "shop", space_manager: false, grant_id: null,
      keys: [{ key: "shop_pickup_note", editable: !limited, via: null, locked: false, code: limited ? "unit_scope_forbids" : null, lock_note: "" }] }] };
    if (path.includes("/cash-sessions")) return { count: 1, next: null, previous: null, results: [closing] };
    if (path.includes("/shop/settings")) return { currency: "inr" };
    if (path.includes("/shop/report")) return { by_currency: [] };
    return { count: 0, next: null, previous: null, results: [] };
  });
});

const panel = (path: string) => wrap(<ShopPanel actions={["manage_shop"]} isSuperadmin={false} makerspace={{ id: 4, name: "Lab", slug: "lab",
  enabled_modules: ["shop"], enabled_features: ["shop.cash_up"] } as never} />, path);

describe("a shop manager limited to one unit", () => {
  beforeEach(() => { limited = true; });

  it("reads why the shop report is not theirs", async () => {
    panel("/admin/shop/reports");
    expect(await screen.findByText(/This report covers the whole space/)).toBeVisible();
    expect(screen.queryByLabelText("From")).toBeNull();
  });

  it("adds no product, because a product has a price", async () => {
    panel("/admin/shop/catalogue");
    await waitFor(() => expect(asked("/products/")).toBeGreaterThan(0));
    await waitFor(() => expect(screen.queryByRole("button", { name: "New product" })).toBeNull());
  });

  it("is told who confirms a colleague's count", async () => {
    wrap(<ShopCashUp makerspaceId={4} canManage unitLimited onLeave={vi.fn()} />);
    const button = await screen.findByRole("button", { name: "Confirm the count" });
    expect(button).toHaveAttribute("aria-disabled", "true");
    expect(screen.getByText("A shop manager of the whole space confirms this count.")).toBeInTheDocument();
  });

  it("sees no totals of a colleague's drawer, and no made-up zero", async () => {
    const { counted_cash: _counted, expected_cash: _expected, variance: _variance, ...hidden } = closing;
    staffRequest.mockImplementation(async () => ({ count: 1, next: null, previous: null, results: [hidden] }));
    wrap(<ShopCashUp makerspaceId={4} canManage unitLimited onLeave={vi.fn()} />);
    expect(await screen.findByText("Opening float")).toBeVisible();
    for (const label of ["Expected in the drawer now", "Counted", "Variance"]) expect(screen.queryByText(label)).toBeNull();
  });

  it("reads prices and the tax rate but cannot change them", () => {
    const access = { ...shopAccess(["manage_shop"], false, { enabled_modules: ["shop"], enabled_features: ["shop.tax"] }), limited: true };
    const form = formFromProduct(undefined, "inr");
    wrap(<><ShopProductFields form={form} onChange={vi.fn()} access={access} />
      <ShopVariantsEditor rows={form.variants} onChange={vi.fn()} onArchive={vi.fn()} linkConsumables={false} showReorder={false} pricesLocked /></>);
    expect(screen.getByLabelText("Price")).toBeDisabled();
    expect(screen.getByRole("spinbutton", { name: /Tax rate/ })).toBeDisabled();
    expect(screen.getByLabelText("SKU or barcode")).toBeEnabled();
    expect(screen.queryByRole("button", { name: "Add a variant" })).toBeNull();
    expect(screen.getByRole("note")).toHaveTextContent("Prices and tax are set by staff of the whole space.");
  });
});

it("leaves a shop manager of the whole space everything", async () => {
  limited = false;
  panel("/admin/shop/reports");
  expect(await screen.findByLabelText("From")).toBeVisible();
  await waitFor(() => expect(asked("/shop/report")).toBeGreaterThan(0));
  expect(screen.queryByText(/This report covers the whole space/)).toBeNull();
});

describe("an order of someone outside the unit", () => {
  const order = { id: 9, makerspace: 4, channel: "online", status: "collected", buyer: 88, buyer_name: "Far", buyer_email: "", guest_name: "",
    guest_email: "", pickup_at: "space", pickup_event: null, currency: "inr", total: "10.00", amount_due: "10.00", created_at: "2026-11-04T09:00:00Z",
    paid_at: "2026-11-04T09:00:00Z", lines: [], returns: [], payment_status: "paid" };
  const show = (outside: boolean) => {
    staffRequest.mockImplementation(async (path: string) => path.includes("/shop/orders/9/") ? { ...order, buyer_outside_unit: outside } : {});
    const access = shopAccess(["manage_shop"], false, { enabled_modules: ["shop"], enabled_features: ["shop.returns", "shop.receipts"] });
    wrap(<ShopOrderDetail makerspaceId={4} orderId={9} access={access} onBack={vi.fn()} />);
  };
  const menu = async () => fireEvent.click(await screen.findByRole("button", { name: "More actions" }));

  it("offers no return and says who can", async () => {
    show(true);
    expect(await screen.findByText(/This buyer is not in your unit/)).toBeVisible();
    await menu();
    expect(await screen.findByText("Receipt")).toBeVisible();
    expect(screen.queryByText("Return items")).toBeNull();
  });

  it("offers it for the unit's own buyer", async () => {
    show(false);
    await menu();
    expect(await screen.findByText("Return items")).toBeVisible();
    expect(screen.queryByText(/This buyer is not in your unit/)).toBeNull();
  });
});

it("says that what you may change in the shop could not be loaded", async () => {
  limited = false;
  const answer = staffRequest.getMockImplementation()!;
  staffRequest.mockImplementation(async (path: string) => {
    if (path.includes("/settings-authority/effective")) throw new Error("offline");
    return answer(path);
  });
  panel("/admin/shop/catalogue");
  expect(await screen.findByText(/Couldn't load what you may change in this shop/)).toBeVisible();
});
