import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TenantProvider } from "../../../lib/tenant";
import { MemberOrdersPage } from "./MemberOrdersPage";
import type { TicketOrder } from "./ticketingApi";

const mocks = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../../lib/api")>("../../../lib/api"),
  memberRequest: mocks.request }));
vi.mock("../../inventory/usePublicInventory", () => ({
  useTenantBootstrap: () => ({ data: { makerspace: { id: 7 } }, isLoading: false }) }));
vi.mock("../../members/MemberAuthPanel", () => ({ MemberAuthPanel: () => <p>Sign in to see your orders</p> }));

const order: TicketOrder = {
  id: 44, kind: "tickets", status: "paid", event: 5, series: null, event_title: "Robot night", currency: "inr",
  subtotal: "20.00", discount_total: "0", fee_total: "1.00", total: "21.00", created_at: "2026-11-01T10:00:00Z",
  paid_at: "2026-11-01T10:05:00Z", checkout_url: "", payment_status: "paid", payment_disputed: false, hold_expires_at: null,
  lines: [{ id: 1, kind: "ticket", label: "Early bird", quantity: 2, unit_amount: "10.00", line_total: "20.00" }],
  seats: [
    { id: 11, event_id: 5, ticket_type_id: 1, status: "claimed", attendee_email: "asha@example.com", registration_id: 31,
      invited_at: null, claimed_at: "2026-11-01T10:06:00Z" },
    { id: 12, event_id: 5, ticket_type_id: 1, status: "unclaimed", attendee_email: "", registration_id: null,
      invited_at: null, claimed_at: null },
  ],
};

function show(path = "/m/lab/member/orders") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[path]}><TenantProvider><Routes>
    <Route path="/m/:slug/member/orders" element={<MemberOrdersPage />} />
    <Route path="/m/:slug/member/orders/:orderId" element={<MemberOrdersPage />} />
  </Routes></TenantProvider></MemoryRouter></QueryClientProvider>);
}

beforeEach(() => { vi.clearAllMocks(); });

// UIUX-AUDIT-1.0.0 (UX-A): a priced order placed while the space has no online payment rail is recorded as
// money owed. The order page showed "Awaiting payment" with no way to pay; it now says where and how.
describe("a pending order with no online payment", () => {
  it("points the buyer at Payments instead of a dead end", async () => {
    mocks.request.mockResolvedValue({ ...order, status: "pending", checkout_url: "", paid_at: null, payment_status: "pending" });
    show("/m/lab/member/orders/44");
    expect(await screen.findByRole("link", { name: "See how to pay" })).toHaveAttribute("href", "/m/lab/member/payments");
    expect(screen.getByRole("link", { name: "Payments" })).toHaveAttribute("href", "/m/lab/member/payments");
    expect(screen.queryByRole("link", { name: "Pay now" })).toBeNull();
  });

  it("keeps the online Pay now when a checkout exists", async () => {
    mocks.request.mockResolvedValue({ ...order, status: "pending", checkout_url: "https://pay.example/session", paid_at: null });
    show("/m/lab/member/orders/44");
    expect(await screen.findByRole("link", { name: /Pay now/ })).toHaveAttribute("href", "https://pay.example/session");
    expect(screen.queryByRole("link", { name: "See how to pay" })).toBeNull();
  });
});
