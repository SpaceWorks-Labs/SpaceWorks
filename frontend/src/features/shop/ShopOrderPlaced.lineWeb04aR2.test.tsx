/** line-web-04a-r2 F10: a guest whose payment page did not open is pointed at Pay online on the order page. */
import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { ShopOrderPlaced } from "./ShopOrderPlaced";
import type { ShopBuyerOrder } from "./shopApi";

const order = { id: 9, pickup_code: "K7Q2", amount_due: "20.00", currency: "inr", expires_at: "2026-11-01T10:30:00Z" } as unknown as ShopBuyerOrder;

it("offers Pay online from the guest order page", () => {
  render(<ShopOrderPlaced placed={{ order, status_token: "tok", signedIn: false, paymentNotOpened: true }} path={(part = "") => `/m/lab/${part}`} />);
  expect(screen.getByText(/^We couldn't open the payment page\. Your order is held until .+\. Pay online from your order page or at the desk before then\.$/)).toBeVisible();
});

it("keeps the desk sentence when no online payment was expected", () => {
  render(<ShopOrderPlaced placed={{ order, status_token: "tok", signedIn: false }} path={(part = "") => `/m/lab/${part}`} />);
  expect(screen.getByText(/at the desk when you collect\./)).toBeVisible();
  expect(screen.queryByText(/couldn't open the payment page/)).toBeNull();
});

it("points a member to their payments page to pay online (line-web-04a-r3 F1)", () => {
  render(<ShopOrderPlaced placed={{ order, status_token: "", signedIn: true, paymentNotOpened: true }} path={(part = "") => `/m/lab/${part}`} />);
  expect(screen.getByText(/^We couldn't open the payment page\. Your order is held until .+\. Pay online from your payments page or at the desk before then\.$/)).toBeVisible();
  expect(screen.getByRole("link", { name: "Pay from your payments page" })).toHaveAttribute("href", "/m/lab/member/payments");
});
