/** line-web-04a-r7 F1: the member's own order list says "Waived" for a waived order, as the order itself does. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { TenantProvider } from "../../../lib/tenant";
import { listMemberShopOrders } from "../../shop/shopApi";
import { MemberShopOrdersPage } from "./MemberShopOrdersPage";

vi.mock("../../events/ticketing/MemberOrdersPage", () => ({
  useMemberSpace: () => ({ makerspaceId: 3, makerspaceSlug: "workshop", loading: false, bootstrap: undefined }),
}));
vi.mock("../../shop/shopApi", async (original) => ({ ...await original<typeof import("../../shop/shopApi")>(), listMemberShopOrders: vi.fn() }));

it("shows a waived order as Waived, not Paid", async () => {
  vi.mocked(listMemberShopOrders).mockResolvedValue({ count: 1, next: null, previous: null, results: [
    { id: 11, status: "paid", payment_waived: true, total: "10.00", currency: "INR", created_at: "2026-11-01T00:00:00Z", lines: [{ quantity: 1 }] },
  ] } as unknown as Awaited<ReturnType<typeof listMemberShopOrders>>);
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={["/m/workshop/member/shop-orders"]}><TenantProvider><Routes>
      <Route path="/m/:slug/member/shop-orders/:orderId?" element={<MemberShopOrdersPage />} />
    </Routes></TenantProvider></MemoryRouter></QueryClientProvider>);
  const order = await screen.findByRole("link", { name: /Order #11/ });
  expect(order).toHaveTextContent("Waived");
  expect(order).not.toHaveTextContent("Paid");
});
