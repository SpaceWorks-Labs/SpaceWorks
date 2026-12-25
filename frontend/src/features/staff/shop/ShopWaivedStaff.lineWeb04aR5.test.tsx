/** line-web-04a-r5 F1: staff read a waived order as waived, not paid. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";

import { shopAccess } from "./shopAccess";
import { ShopOrderDetail } from "./ShopOrderDetail";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async () => ({ ...(await vi.importActual<object>("../../../lib/api")), staffRequest }));

it("shows a waived order to staff without a payment received or a total charged", async () => {
  staffRequest.mockImplementation(async (path: string) => path.includes("/shop/orders/9/") ? { id: 9, makerspace: 4, channel: "online",
    status: "paid", buyer: 88, buyer_name: "Ada", buyer_email: "", guest_name: "", guest_email: "", pickup_at: "space", pickup_event: null,
    currency: "inr", total: "500.00", amount_due: "500.00", created_at: "2026-11-04T09:00:00Z", paid_at: "2026-11-04T09:05:00Z",
    lines: [], returns: [], payment_status: "waived" } : {});
  render(<MemoryRouter initialEntries={["/admin/shop"]}><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <ShopOrderDetail makerspaceId={4} orderId={9} onBack={vi.fn()}
      access={shopAccess(["manage_shop"], false, { enabled_modules: ["shop"], enabled_features: ["shop.receipts"] })} />
  </QueryClientProvider></MemoryRouter>);
  expect(await screen.findByText("Waived, nothing was charged")).toBeVisible();
  expect(screen.queryByText("Payment received")).toBeNull();
  expect(screen.queryByText("Total charged")).toBeNull();
});
