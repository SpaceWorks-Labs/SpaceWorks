/** line-web-04a-r3 F5: a receipt for tax added on top reads "Tax", and the staff list shows what is due, not the net. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";

import { ShopBuyerOrderView } from "../../shop/ShopBuyerOrderView";
import type { ShopBuyerOrder } from "../../shop/shopApi";
import { ShopOrders } from "./ShopOrders";
import { ShopReceiptDocument } from "./ShopReceiptDocument";
import { shopAccess } from "./shopAccess";
import type { ShopReceipt } from "./staffShopOrdersApi";

const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

const receipt = (taxInclusive: boolean) => ({ order_id: 7, space_name: "Lab", supplier_gstin: "", document_number: "R-1",
  document_title: "Receipt", issued_at: "2026-11-01T10:00:00Z", buyer_name: "", pickup_code: "K7", channel: "online", currency: "inr",
  lines: [], subtotal: "100.00", discount_total: "0", tax_total: "18.00", total: "118.00", tax_inclusive: taxInclusive,
  status: "paid", paid: true, method: "", notes: [] }) as unknown as ShopReceipt;

it("labels tax added on top as Tax, and included tax as Tax included", () => {
  const { unmount } = render(<ShopReceiptDocument receipt={receipt(false)} format="a4" />);
  expect(screen.getByText("Tax", { selector: "dt" })).toBeInTheDocument();
  expect(screen.queryByText("Tax included")).toBeNull();
  unmount();
  render(<ShopReceiptDocument receipt={receipt(true)} format="a4" />);
  expect(screen.getByText("Tax included")).toBeInTheDocument();
});

it("lists an order at what is due", async () => {
  api.staffRequest.mockResolvedValue({ count: 1, next: null, previous: null, status_counts: {}, results: [{ id: 7, status: "paid",
    channel: "online", buyer_name: "Asha", total: "100.00", amount_due: "118.00", currency: "INR", pickup_code: "AB12", created_at: "2026-11-01T10:00:00Z" }] });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={["/m/lab/admin/shop/orders"]}>
    <ShopOrders makerspaceId={4} access={shopAccess(["manage_shop"], false, { enabled_modules: ["shop"], enabled_features: [] })} /></MemoryRouter></QueryClientProvider>);
  expect(await screen.findByText(/118/)).toBeInTheDocument();
  expect(screen.queryByText(/100\.00/)).toBeNull();
});

it("shows the Subtotal the tax was added to on the buyer's order", () => {
  const order = { id: 8, status: "paid", channel: "online", pickup_code: "", pickup_at: "space", pickup_event_title: "",
    pickup_requires_staff_confirmation: false, currency: "inr", subtotal: "1000.00", discount_total: "0", total: "1000.00", tax_inclusive: false,
    tax_total: "180.00", amount_due: "1180.00", space_name: "Lab", returns: [], lines: [], created_at: "2026-11-01T10:00:00Z",
    paid_at: "2026-11-01T11:00:00Z", expires_at: null, ready_at: null, collected_at: null, closed_at: null, payment_waived: false } as ShopBuyerOrder;
  render(<ShopBuyerOrderView order={order} />);
  expect([...document.querySelectorAll("dl dt")].map(node => node.textContent)).toEqual(["Subtotal", "Tax", "Total charged"]);
});
