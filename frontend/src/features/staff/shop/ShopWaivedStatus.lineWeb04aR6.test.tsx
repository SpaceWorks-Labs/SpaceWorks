/** line-web-04a-r6 F3: a waived order took no money, so staff never read "Paid" on its pill, and cancelling or
 *  returning it never promises a refund case. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";

import { moneyTaken, orderStatus } from "../../shop/shopApi";
import { shopAccess } from "./shopAccess";
import { ShopOrderDetail } from "./ShopOrderDetail";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async () => ({ ...(await vi.importActual<object>("../../../lib/api")), staffRequest }));

const order = { id: 9, makerspace: 4, channel: "online", status: "paid", buyer: 88, buyer_name: "Ada", buyer_email: "", guest_name: "",
  guest_email: "", pickup_at: "space", pickup_event: null, currency: "inr", total: "500.00", amount_due: "500.00",
  created_at: "2026-11-04T09:00:00Z", paid_at: "2026-11-04T09:05:00Z", lines: [], returns: [], payment_status: "waived" };

it("shows a waived paid order as Waived and cancels it without a refund case", async () => {
  staffRequest.mockImplementation(async (path: string) => path.includes("/shop/orders/9/") ? order : {});
  render(<MemoryRouter initialEntries={["/admin/shop"]}><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <ShopOrderDetail makerspaceId={4} orderId={9} onBack={vi.fn()}
      access={shopAccess(["manage_shop"], false, { enabled_modules: ["shop"], enabled_features: ["shop.returns"] })} />
  </QueryClientProvider></MemoryRouter>);
  expect(await screen.findAllByText("Waived")).not.toHaveLength(0);
  expect(screen.queryByText("Paid")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "More actions" }));
  fireEvent.click(await screen.findByRole("menuitem", { name: "Cancel order" }));
  expect(await screen.findByRole("dialog")).toBeVisible();
  expect(screen.queryByText(/refund case/i)).toBeNull();
});

it("takes money only for a settled, non-zero, unwaived order", () => {
  expect(moneyTaken({ paid_at: "x", amount_due: "5", payment_status: "paid_online" })).toBe(true);
  expect(moneyTaken({ paid_at: "x", amount_due: "5", payment_status: "waived" })).toBe(false);
  expect(moneyTaken({ paid_at: "x", amount_due: "5", payment_waived: true })).toBe(false);
  expect(moneyTaken({ paid_at: null, amount_due: "5" })).toBe(false);
  expect(moneyTaken({ paid_at: "x", amount_due: "0.00" })).toBe(false);
  expect(orderStatus("paid", true).label).toBe("Waived");
  expect(orderStatus("ready", true).label).toBe("Ready to collect");
});
