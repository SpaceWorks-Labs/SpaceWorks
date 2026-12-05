import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ShopOrders } from "./ShopOrders";
import { shopAccess } from "./shopAccess";

const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

const access = shopAccess(["manage_shop"], false, { enabled_modules: ["shop"], enabled_features: [] });
const counts = { held: 0, awaiting_payment: 2, paid: 3, ready: 1, collected: 9, cancelled: 0, unfulfilled: 0, refunded: 0 };
const page = { count: 3, next: null, previous: null, status_counts: counts,
  results: [{ id: 7, status: "paid", channel: "online", buyer_name: "Asha", total: "10.00", currency: "INR", pickup_code: "AB12", created_at: "2026-11-01T10:00:00Z" }] };

function wrap(path: string) {
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={[path]}><ShopOrders makerspaceId={4} access={access} /></MemoryRouter></QueryClientProvider>);
}

describe("shop order queues (DEEP-UX-4)", () => {
  beforeEach(() => { api.staffRequest.mockReset(); api.staffRequest.mockResolvedValue(page); });

  it("opens the queue a dashboard counter links to", async () => {
    wrap("/m/lab/admin/shop/orders?status=paid");
    await waitFor(() => expect(api.staffRequest).toHaveBeenCalledWith(expect.stringMatching(/\/orders\/\?page=1&status=paid$/)));
    expect(await screen.findByRole("tab", { name: /To prepare/ })).toHaveAttribute("aria-selected", "true");
  });

  it("shows a count on every queue tab and switches queue from a tab", async () => {
    wrap("/m/lab/admin/shop/orders");
    const ready = await screen.findByRole("tab", { name: /Ready to collect/ });
    // The tabs render before the page (and its status_counts) arrives.
    await waitFor(() => expect(ready).toHaveTextContent("1"));
    expect(screen.getByRole("tab", { name: /All orders/ })).toHaveTextContent("15");
    fireEvent.click(ready);
    await waitFor(() => expect(api.staffRequest).toHaveBeenCalledWith(expect.stringMatching(/status=ready$/)));
  });

  it("searches by buyer or order number through the q filter", async () => {
    wrap("/m/lab/admin/shop/orders?q=Asha");
    await waitFor(() => expect(api.staffRequest).toHaveBeenCalledWith(expect.stringMatching(/\/orders\/\?page=1&q=Asha$/)));
    expect(await screen.findByRole("button", { name: /Remove Buyer or number: Asha/ })).toBeInTheDocument();
  });
});
