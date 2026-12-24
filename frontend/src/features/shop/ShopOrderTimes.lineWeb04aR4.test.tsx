/** line-web-04a-r4 F2: an order's times, its history and its printed receipt read on the space's clock and name the
 *  zone when it is not the reader's. Pacific/Chatham is +13:45 in summer and +12:45 after 2027-04-04. */
import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { ShopReceiptDocument } from "../staff/shop/ShopReceiptDocument";
import type { ShopReceipt } from "../staff/shop/staffShopOrdersApi";
import { ShopBuyerOrderView } from "./ShopBuyerOrderView";
import { ShopOrderHistory } from "./ShopOrderHistory";
import type { ShopBuyerOrder } from "./shopApi";

const zone = "Pacific/Chatham";
const order = {
  id: 9, status: "held", channel: "online", pickup_at: "space", space_name: "", pickup_code: "K7Q2", currency: "inr",
  subtotal: "0", discount_total: "0", total: "0", tax_total: "0", amount_due: "0", lines: [], returns: [],
  created_at: "2026-12-19T12:30:00Z", expires_at: "2026-12-19T12:30:00Z", paid_at: null, ready_at: null,
  collected_at: null, closed_at: null, space_timezone: zone,
} as unknown as ShopBuyerOrder;

it("shows the staff view's hold and order time on the space's clock", () => {
  render(<ShopBuyerOrderView staff order={order} />);
  expect(screen.getByText(/Held until Dec 20, 2026, 2:15\sAM GMT\+13:45/)).toBeVisible();
  expect(screen.getByText(/Order #9 · Dec 20, 2026, 2:15\sAM GMT\+13:45/)).toBeVisible();
});

it("prints the receipt's date on the space's clock", () => {
  const receipt = { order_id: 9, space_name: "Lab", supplier_gstin: "", document_number: "", document_title: "",
    issued_at: "2026-12-19T12:30:00Z", space_timezone: zone, buyer_name: "", pickup_code: "K7", channel: "online",
    currency: "inr", lines: [], subtotal: "0", discount_total: "0", tax_total: "0", total: "0", status: "paid", paid: true,
    method: "", notes: [] } as unknown as ShopReceipt;
  render(<ShopReceiptDocument receipt={receipt} format="a4" />);
  expect(screen.getByText(/^Dec 20, 2026, 2:15\sAM GMT\+13:45$/)).toBeVisible();
});

it("keeps the order history on the same clock across the clock change", () => {
  render(<ShopOrderHistory order={{ ...order, status: "collected", collected_at: "2027-04-04T20:15:00Z" } as ShopBuyerOrder} />);
  expect(screen.getByText(/^Apr 5, 2027, 9:00\sAM GMT\+12:45$/)).toBeVisible();
  expect(screen.getByText(/^Dec 20, 2026, 2:15\sAM GMT\+13:45$/)).toBeVisible();
});
