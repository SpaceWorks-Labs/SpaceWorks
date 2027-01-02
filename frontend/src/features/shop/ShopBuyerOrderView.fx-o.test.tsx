import { render, screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { ShopBuyerOrderView } from "./ShopBuyerOrderView";
import { shopMoney, type ShopBuyerOrder } from "./shopApi";

it.each([
  [true, "1180.00", "Tax included"],
  [false, "1000.00", "Tax"],
])("shows the frozen gross total with the matching tax treatment (inclusive: %s)", (inclusive, total, taxLabel) => {
  const order: ShopBuyerOrder = {
    id: 8, status: "paid", channel: "online", pickup_code: "", pickup_at: "space", pickup_event_title: "",
    pickup_requires_staff_confirmation: false, currency: "inr", subtotal: total, discount_total: "0", total,
    tax_inclusive: inclusive, tax_total: "180.00", amount_due: "1180.00", space_name: "Lab", returns: [],
    lines: [], created_at: "2026-11-01T10:00:00Z", paid_at: "2026-11-01T11:00:00Z", expires_at: null,
    ready_at: null, collected_at: null, closed_at: null, payment_waived: false,
  };
  render(<ShopBuyerOrderView order={order} />);
  expect(screen.getByText(taxLabel).nextElementSibling).toHaveTextContent(shopMoney("180.00", "inr"));
  const money = screen.getByText("Total charged").parentElement!;
  expect(within(money).getByText(shopMoney("1180.00", "inr"))).toBeVisible();
});
