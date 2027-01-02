import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { Link, MemoryRouter, Route, Routes, useParams } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { TenantProvider } from "../../../lib/tenant";
import { listMemberShopOrders } from "../../shop/shopApi";
import { MemberShopOrdersPage } from "./MemberShopOrdersPage";

const tenant = vi.hoisted(() => ({ bootstrap: undefined as { modules: string[]; features: string[] } | undefined }));
vi.mock("../../events/ticketing/MemberOrdersPage", () => ({
  useMemberSpace: () => {
    const { slug = "workshop" } = useParams();
    return { makerspaceId: slug === "studio" ? 4 : 3, makerspaceSlug: slug, loading: false, bootstrap: tenant.bootstrap };
  },
}));
vi.mock("../../shop/shopApi", async (original) => ({ ...await original<typeof import("../../shop/shopApi")>(), listMemberShopOrders: vi.fn() }));
vi.mock("./MemberShopOrderDetail", () => ({ MemberShopOrderDetail: ({ orderId, backHref }: { orderId: number; backHref: string }) => <a href={backHref}>Back from order {orderId}</a> }));

function show() {
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={["/m/workshop/member/shop-orders"]}><TenantProvider>
      <Link to="/m/studio/member/shop-orders">Studio orders</Link><Routes>
      <Route path="/m/:slug/member/shop-orders/:orderId?" element={<MemberShopOrdersPage />} />
    </Routes></TenantProvider></MemoryRouter></QueryClientProvider>);
}
beforeEach(() => { vi.resetAllMocks(); tenant.bootstrap = undefined; });
describe("member shop orders navigation", () => {
  it("does not render the previous space's order as a link in the new space", async () => {
    type Orders = Awaited<ReturnType<typeof listMemberShopOrders>>;
    let finish!: (data: Orders) => void;
    vi.mocked(listMemberShopOrders).mockImplementation(spaceId => spaceId === 4
      ? new Promise(resolve => { finish = resolve; })
      : Promise.resolve({ count: 1, next: null, previous: null, results: [
        { id: 11, status: "paid", channel: "online", space_name: "Workshop", currency: "INR",
          subtotal: "10.00", discount_total: "0.00", total: "10.00", tax_total: "0.00", amount_due: "0.00",
          pickup_code: "SHOP11", pickup_at: "2026-11-02T00:00:00Z", pickup_event_title: "", pickup_requires_staff_confirmation: false,
          created_at: "2026-11-01T00:00:00Z", paid_at: "2026-11-01T00:00:00Z", expires_at: null,
          ready_at: null, collected_at: null, closed_at: null, payment_waived: false, lines: [], returns: [] },
      ] }));
    show();
    expect(await screen.findByRole("link", { name: /Order #11/ })).toHaveAttribute("href", "/m/workshop/member/shop-orders/11");
    fireEvent.click(screen.getByRole("link", { name: "Studio orders" }));
    await waitFor(() => expect(listMemberShopOrders).toHaveBeenCalledWith(4, 1));
    expect(screen.queryByRole("link", { name: /Order #11/ })).toBeNull();
    finish({ count: 0, next: null, previous: null, results: [] });
    expect(await screen.findByText("You have no shop orders yet.")).toBeVisible();
  });
  it("provides tenant-aware member and shop links in the empty state", async () => {
    vi.mocked(listMemberShopOrders).mockResolvedValue({ count: 0, results: [], next: null, previous: null });
    show(); await screen.findByText("You have no shop orders yet.");
    expect(screen.getByRole("link", { name: "Member area" })).toHaveAttribute("href", "/m/workshop/member");
    for (const link of screen.getAllByRole("link", { name: "Visit the shop" })) expect(link).toHaveAttribute("href", "/m/workshop/shop");
  });
  it("shows singular and plural quantities and returns from an order to the tenant list", async () => {
    const row = (id: number, quantities: number[]) => ({ id, status: "paid", total: "10.00", currency: "INR", created_at: "2026-11-01T00:00:00Z", lines: quantities.map(quantity => ({ quantity })) });
    vi.mocked(listMemberShopOrders).mockResolvedValue({ count: 2, results: [row(11, [1]), row(12, [1, 2])], next: null, previous: null } as Awaited<ReturnType<typeof listMemberShopOrders>>);
    show(); const order = await screen.findByRole("link", { name: /Order #11/ });
    expect(order).toHaveAttribute("href", "/m/workshop/member/shop-orders/11");
    expect(order).toHaveTextContent("1 item"); expect(screen.getByRole("link", { name: /Order #12/ })).toHaveTextContent("3 items");
    fireEvent.click(order); expect(await screen.findByRole("link", { name: "Back from order 11" })).toHaveAttribute("href", "/m/workshop/member/shop-orders");
  });
});

it.each(["shop", "shop.online"])("%s off hides Visit the shop from order history", async gate => {
  vi.mocked(listMemberShopOrders).mockResolvedValue({ count: 0, results: [], next: null, previous: null });
  tenant.bootstrap = { modules: gate === "shop" ? [] : ["shop"], features: gate === "shop.online" ? [] : ["shop.online"] };
  const off = show();
  if (gate === "shop") {
    expect(screen.getByRole("alert")).toHaveTextContent("This shop is not available.");
    expect(vi.mocked(listMemberShopOrders)).not.toHaveBeenCalled();
  } else {
    expect(await screen.findByText("You have no shop orders yet.")).toBeVisible();
  }
  expect(screen.queryAllByRole("link", { name: "Visit the shop" })).toHaveLength(0);
  off.unmount();

  tenant.bootstrap = { modules: ["shop"], features: ["shop.online"] };
  show();
  expect(await screen.findByText("You have no shop orders yet.")).toBeVisible();
  expect(screen.getAllByRole("link", { name: "Visit the shop" }).length).toBeGreaterThan(0);
});
