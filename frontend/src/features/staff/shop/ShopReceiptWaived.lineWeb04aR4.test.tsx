/** line-web-04a-r4 F3: a waived order took no money. Its receipt and its history never say "Paid" or "Payment received". */
import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { ShopOrderHistory } from "../../shop/ShopOrderHistory";
import type { ShopBuyerOrder } from "../../shop/shopApi";
import { ShopReceiptDocument } from "./ShopReceiptDocument";
import type { ShopReceipt } from "./staffShopOrdersApi";

const receipt = {
  order_id: 9, space_name: "Lab", supplier_gstin: "", document_number: "", document_title: "", issued_at: null, buyer_name: "",
  pickup_code: "K7", channel: "online", currency: "inr", lines: [], subtotal: "500.00", discount_total: "0", tax_total: "0",
  total: "500.00", status: "paid", paid: true, method: "", notes: [], waived: true,
} as unknown as ShopReceipt;

it("prints a waived receipt as waived, never paid", () => {
  render(<ShopReceiptDocument receipt={receipt} format="a4" />);
  expect(screen.getByText("Waived, nothing was charged")).toBeVisible();
  expect(screen.getByText("Order total")).toBeVisible();
  expect(screen.queryByText(/^Paid/)).toBeNull();
});

it("shows a waived order's history without a payment", () => {
  const order = { status: "paid", amount_due: "500.00", currency: "inr", created_at: "2026-12-19T10:00:00Z", paid_at: "2026-12-19T11:00:00Z",
    ready_at: null, collected_at: null, closed_at: null, returns: [], lines: [], payment_waived: true } as unknown as ShopBuyerOrder;
  render(<ShopOrderHistory order={order} />);
  expect(screen.getByText("Waived, nothing was charged")).toBeVisible();
  expect(screen.queryByText("Payment received")).toBeNull();
});
