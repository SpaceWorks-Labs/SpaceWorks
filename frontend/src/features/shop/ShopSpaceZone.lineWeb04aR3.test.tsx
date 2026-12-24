/** line-web-04a-r3 F4: "held until" and pickup times read on the space's (or event's) clock, naming the zone when it is
 *  not the reader's. Pacific/Chatham (+13:45 in December) is nobody's reader zone here, so the old reader-clock text
 *  showed a different hour and no zone. */
import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { pickupEventWhen } from "./pickupPreference";
import { ShopBuyerOrderView } from "./ShopBuyerOrderView";
import { ShopOrderPlaced } from "./ShopOrderPlaced";
import type { ShopBuyerOrder } from "./shopApi";

const zone = "Pacific/Chatham";
const expires = "2026-12-19T12:30:00Z"; // 02:15 on 20 Dec in Chatham
const order = {
  id: 8, status: "held", channel: "online", pickup_code: "K7Q2", pickup_at: "space", pickup_event_title: "",
  pickup_requires_staff_confirmation: false, currency: "inr", subtotal: "20.00", discount_total: "0", total: "20.00",
  tax_inclusive: true, tax_total: "0", amount_due: "20.00", space_name: "Lab", returns: [], lines: [],
  created_at: "2026-12-19T10:00:00Z", paid_at: null, expires_at: expires, ready_at: null, collected_at: null,
  closed_at: null, space_timezone: zone,
} as unknown as ShopBuyerOrder;
const spaceClock = /Dec 20, 2026,? 2:15\sAM GMT\+13:45/;

it("shows the hold on the space's clock after placing the order", () => {
  render(<ShopOrderPlaced placed={{ order, status_token: "tok", signedIn: false }} path={(part = "") => `/m/lab/${part}`} />);
  expect(screen.getByText(spaceClock)).toBeVisible();
});

it("shows the hold on the space's clock on the order page", () => {
  render(<ShopBuyerOrderView order={order} />);
  expect(screen.getAllByText(spaceClock).length).toBeGreaterThan(0);
});

it("reads a pickup event without its own zone on the space's clock", () => {
  expect(pickupEventWhen({ id: 1, title: "Open day", starts_at: expires }, zone)).toMatch(spaceClock);
  expect(pickupEventWhen({ id: 1, title: "Open day", starts_at: expires, timezone_name: "Not/AZone" }, zone)).toMatch(spaceClock);
});
