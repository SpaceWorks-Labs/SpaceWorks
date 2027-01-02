// line-web-02 round 2, P5-F11 and F12: the ticket shop access-code field and the member order reminder announcement.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../lib/api";
import { TenantProvider } from "../../lib/tenant";
import { EventTicketShop } from "../../features/events/ticketing/EventTicketShop";
import { MemberOrderDetail } from "../../features/events/ticketing/MemberOrderDetail";
import type { TicketOrder, TicketShop } from "../../features/events/ticketing/ticketingApi";

const mocks = vi.hoisted(() => ({ member: vi.fn(), tenant: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<object>(), memberRequest: mocks.member, tenantPublicRequest: mocks.tenant }));

const client = () => new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
beforeEach(() => { mocks.member.mockReset(); mocks.tenant.mockReset(); });

it("P5-F11 keeps Unlock outside the access-code input's label", async () => {
  const shop = { event_id: 5, orders_enabled: true, currency: "inr", booking_fee_fixed: "0", booking_fee_bps: 0, max_tickets_per_order: 4,
    promo_codes_enabled: false, policy: { text: "Ask us.", overridden: true, terms: null }, ticket_types: [{ id: 1, name: "Early bird", amount: "10.00", audience: "public", pricing_mode: "fixed",
      min_amount: "0", seats_per_ticket: 1, min_quantity: 1, per_order_limit: 0, spots_left: 3, sold_out: false, next_tier: null }], addons: [] } as unknown as TicketShop;
  mocks.tenant.mockResolvedValue(shop);
  render(<QueryClientProvider client={client()}><EventTicketShop makerspaceSlug="lab" makerspaceId={7} publicToken="tok"
    ordersHref={id => `/member/orders/${id}`} /></QueryClientProvider>);
  await screen.findByText("Early bird");
  const input = screen.getByRole("textbox", { name: "Access code", hidden: true });
  expect(input).toBeInTheDocument();
  const unlock = screen.getByRole("button", { name: "Unlock", hidden: true });
  expect(unlock.closest("label")).toBeNull();
});

const order = { id: 44, kind: "tickets", status: "paid", event: 5, series: null, event_title: "Robot night", currency: "inr",
  subtotal: "20.00", discount_total: "0", fee_total: "0", total: "20.00", created_at: "2026-11-01T10:00:00Z", paid_at: "2026-11-01T10:05:00Z",
  checkout_url: "", payment_status: "paid", payment_disputed: false, hold_expires_at: null,
  lines: [{ id: 1, kind: "ticket", label: "Early bird", quantity: 2, unit_amount: "10.00", line_total: "20.00" }],
  seats: [{ id: 12, event_id: 5, ticket_type_id: 1, status: "unclaimed", attendee_email: "guest@example.test", registration_id: null, invited_at: null, claimed_at: null }] } as unknown as TicketOrder;
const showOrder = () => render(<QueryClientProvider client={client()}><MemoryRouter><TenantProvider>
  <MemberOrderDetail makerspaceId={7} makerspaceSlug="lab" orderId={44} /></TenantProvider></MemoryRouter></QueryClientProvider>);

it("P5-F12 announces a successful reminder", async () => {
  mocks.member.mockImplementation(async (path: string) => path.includes("/chase") ? { ...order, reminders_sent: 1 } : order);
  showOrder();
  fireEvent.click(await screen.findByRole("button", { name: "Remind people to claim" }));
  expect(await screen.findByText("1 reminder sent.")).toBeVisible();
  expect(screen.getAllByRole("status").some(node => node.textContent === "1 reminder sent.")).toBe(true);
});

it("P5-F12 shows only the error of the current action, not a stale one", async () => {
  mocks.member.mockImplementation(async (path: string) => {
    if (path.includes("/claim/")) throw new StructuredApiError(409, { detail: "Seat taken" });
    return path.includes("/chase") ? { ...order, reminders_sent: 1 } : order;
  });
  showOrder();
  fireEvent.click(await screen.findByRole("button", { name: "This one is mine" }));
  expect(await screen.findByRole("alert")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Remind people to claim" }));
  await screen.findByText("1 reminder sent.");
  await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
});
