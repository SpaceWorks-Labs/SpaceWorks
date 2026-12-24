/** line-web-04a-r4 F1: a free basket is settled in the first answer, so a NEW free order arrives as `paid`. It must
 *  read "Order placed. Nothing to pay.", never as an earlier order found by a retry. */
import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { ShopOrderPlaced } from "./ShopOrderPlaced";
import type { ShopBuyerOrder } from "./shopApi";

const order = { id: 9, pickup_code: "K7Q2", amount_due: "0.00", currency: "inr", expires_at: "2026-11-01T10:30:00Z" } as unknown as ShopBuyerOrder;
const show = (status: string) => render(<ShopOrderPlaced placed={{ order: { ...order, status }, status_token: "tok", signedIn: false }}
  path={(part = "") => `/m/lab/${part}`} />);

it("shows a new free order as placed with nothing to pay", () => {
  show("paid");
  expect(screen.getByText("Order placed")).toBeVisible();
  expect(screen.getByText("Nothing to pay. Collect it at the desk.")).toBeVisible();
  expect(screen.queryByText(/earlier order|already paid|Held until/)).toBeNull();
});

it("says a free order was collected, not that it was paid", () => {
  show("collected");
  expect(screen.getByText("Nothing to pay. This order has been collected.")).toBeVisible();
  expect(screen.queryByText(/already paid/)).toBeNull();
});

it("still shows a priced paid order as the earlier one a retry found", () => {
  render(<ShopOrderPlaced placed={{ order: { ...order, status: "paid", amount_due: "20.00" }, status_token: "tok", signedIn: false }}
    path={(part = "") => `/m/lab/${part}`} />);
  expect(screen.getByText("Your earlier order")).toBeVisible();
});
