import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { EventTicketShop } from "./EventTicketShop";

const { memberRequest, tenantPublicRequest } = vi.hoisted(() => ({ memberRequest: vi.fn(), tenantPublicRequest: vi.fn() }));
vi.mock("../../../lib/api", async importOriginal => ({
  ...await importOriginal<object>(), memberRequest, tenantPublicRequest,
}));

it("uses the original ticket-order key and body when the buyer retries", async () => {
  const policy = { text: "", overridden: false, terms: null };
  tenantPublicRequest.mockResolvedValue({
    event_id: 5, orders_enabled: true, currency: "usd", max_tickets_per_order: 4, policy, addons: [],
    ticket_types: [{ id: 1, name: "General", amount: "10", audience: "public", pricing_mode: "fixed",
      seats_per_ticket: 1, min_quantity: 1, per_order_limit: 0, sold_out: false, spots_left: 2 }],
  });
  const orders: RequestInit[] = [];
  memberRequest.mockImplementation(async (path: string, init: RequestInit) => {
    if (path.endsWith("/quote/")) return {
      quote: { currency: "usd", subtotal: "10", discount_total: "0", total: "10", digest: "quote-1", lines: [] },
      policy, seats: 1,
    };
    orders.push(init);
    throw new Error("Response lost");
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><EventTicketShop makerspaceSlug="lab" makerspaceId={7} publicToken="tok"
    ordersHref={id => `/member/orders/${id}`} /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "More General" }));
  fireEvent.click(screen.getByRole("button", { name: "Review order" }));
  const pay = await screen.findByRole("button", { name: "Continue to payment" });
  fireEvent.click(pay);
  expect(await screen.findByText("Something went wrong. Try again.")).toBeVisible();
  fireEvent.click(pay);
  await waitFor(() => expect(orders).toHaveLength(2));
  const key = new Headers(orders[0].headers).get("Idempotency-Key");
  expect(key).toMatch(/^[0-9a-f-]{36}$/);
  expect(new Headers(orders[1].headers).get("Idempotency-Key")).toBe(key);
  expect(orders[1].body).toBe(orders[0].body);
});
