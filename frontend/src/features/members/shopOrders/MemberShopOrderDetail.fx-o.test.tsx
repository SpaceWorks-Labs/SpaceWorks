import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { MemberShopOrderDetail } from "./MemberShopOrderDetail";

vi.mock("../../shop/ShopBuyerOrderView", () => ({ ShopBuyerOrderView: () => <p>Order details</p> }));
vi.mock("../../shop/shopApi", async original => {
  const actual = await original<typeof import("../../shop/shopApi")>();
  return { ...actual, fetchMemberShopOrder: vi.fn().mockResolvedValue({ id: 9, status: "held", space_name: "Lab" }),
    cancelMemberShopOrder: vi.fn().mockResolvedValue({ id: 9, status: "cancelled", space_name: "Lab" }) };
});

it("invalidates the member charge after cancelling an unpaid order", async () => {
  const client = new QueryClient();
  const charges = ["member", "lab", "payments"];
  client.setQueryData(charges, [{ id: 8, status: "pending" }]);
  render(<QueryClientProvider client={client}><MemoryRouter>
    <MemberShopOrderDetail orderId={9} backHref="/m/lab/member/shop-orders" />
  </MemoryRouter></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Cancel order" }));
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cancel order" }));
  await waitFor(() => expect(client.getQueryState(charges)?.isInvalidated).toBe(true));
});
