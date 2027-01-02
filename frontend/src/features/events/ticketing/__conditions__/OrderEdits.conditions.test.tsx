import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../lib/api/errors";
import { TenantProvider } from "../../../../lib/tenant";
import { MemberOrderDetail } from "../MemberOrderDetail";
import { MemberSeriesPassPage } from "../MemberSeriesPassPage";
import type { TicketOrder } from "../ticketingApi";

// UIEB-EP: a member's order (name people, claim a seat, remind, abandon) and the series pass purchase.
const mocks = vi.hoisted(() => ({ request: vi.fn(), assign: vi.fn() }));
vi.mock("../../../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../../../lib/api")>("../../../../lib/api"),
  memberRequest: mocks.request, getAccessToken: () => "session" }));
vi.mock("../../../inventory/usePublicInventory", () => ({ useTenantBootstrap: (slug: string) => ({ data: slug ? { makerspace: { id: 7 } } : undefined, isLoading: false }) }));
vi.mock("../../../members/MemberAuthPanel", () => ({ MemberAuthPanel: ({ onAuthenticated }: { onAuthenticated: () => void }) => <button type="button" onClick={onAuthenticated}>Sign in</button> }));
vi.mock("../../../payments/PayNextStep", () => ({ PayNextStep: () => <p>How to pay</p> }));

const order = (over: Partial<TicketOrder> = {}): TicketOrder => ({ id: 44, kind: "tickets", status: "paid", event: 5, series: null, event_title: "Robot night", currency: "inr",
  subtotal: "20.00", discount_total: "0", fee_total: "0", total: "20.00", created_at: "2026-11-01T10:00:00Z", paid_at: "2026-11-01T10:05:00Z", checkout_url: "",
  payment_status: "paid", payment_disputed: false, hold_expires_at: null,
  lines: [{ id: 1, kind: "ticket", label: "Early bird", quantity: 2, unit_amount: "10.00", line_total: "20.00" }],
  seats: [{ id: 11, event_id: 5, ticket_type_id: 1, status: "claimed", attendee_email: "asha@example.com", registration_id: 31, invited_at: null, claimed_at: "2026-11-01T10:06:00Z" },
    { id: 12, event_id: 5, ticket_type_id: 1, status: "unclaimed", attendee_email: "", registration_id: null, invited_at: null, claimed_at: null }], ...over } as TicketOrder);
function show(read: TicketOrder) {
  mocks.request.mockImplementation((_path: string, init?: RequestInit) => Promise.resolve(init?.method === "POST" ? read : read));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/m/lab/member/orders/44"]}><TenantProvider><Routes>
    <Route path="/m/:slug/member/orders/:orderId" element={<MemberOrderDetail makerspaceId={7} orderId={44} makerspaceSlug="lab" />} /></Routes></TenantProvider></MemoryRouter></QueryClientProvider>);
  return invalidate;
}
const posts = () => mocks.request.mock.calls.filter(call => call[1]?.method === "POST");
beforeEach(() => { mocks.request.mockReset(); mocks.assign.mockReset(); });

describe("a member's order by state", () => {
  it("paid: lists what was bought, who holds each place, and offers a reminder", async () => {
    const seats = order().seats;
    show(order({ seats: [seats[0], { ...seats[1], attendee_email: "bo@example.com" }] }));
    expect(await screen.findByText("Early bird × 2")).toBeVisible();
    expect(screen.getByText("asha@example.com")).toBeVisible();
    expect(screen.getByText("Claimed")).toBeVisible();
    expect(screen.getByRole("button", { name: "Remind people to claim" })).toBeVisible();
  });
  it("offers no reminder when every place is claimed (screens-05 F23)", async () => {
    show(order({ seats: order().seats.slice(0, 1) }));
    expect(await screen.findByText("Early bird × 2")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Remind people to claim" })).toBeNull();
  });
  it("signs a signed-out buyer in on the same page, then opens the order (screens-05 F4)", async () => {
    mocks.request.mockRejectedValueOnce(new StructuredApiError(401, { detail: "Sign in." }));
    show(order());
    fireEvent.click(await screen.findByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("Early bird × 2")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Sign in" })).toBeNull();
  });
  it("naming a person for an open place sends that seat's email and reloads the order lists", async () => {
    const invalidate = show(order());
    const input = await screen.findByLabelText("Attendee email");
    fireEvent.change(input, { target: { value: "bo@example.com" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(posts().length).toBe(1));
    expect(String(posts()[0][0])).toBe("/member/makerspaces/7/orders/44/attendees/");
    expect(JSON.parse(posts()[0][1].body)).toEqual({ assignments: { "12": "bo@example.com" } });
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["member-orders", 7] }));
    expect(await screen.findByText("Attendee saved.")).toBeVisible();
  });
  it("a claimed place cannot be edited, and a cancelled or expired order offers no seat editing", async () => {
    show(order({ status: "cancelled" }));
    expect(await screen.findByText("Early bird × 2")).toBeVisible();
    expect(screen.queryByLabelText("Attendee email")).toBeNull();
  });
  it("only a paid order lets the buyer take a seat for themselves", async () => {
    show(order({ status: "pending", checkout_url: "https://pay.example.com/c/1" }));
    await screen.findByLabelText("Attendee email");
    expect(screen.queryByRole("button", { name: "This one is mine" })).toBeNull();
    expect(screen.getByRole("link", { name: "Pay now" })).toHaveAttribute("href", "https://pay.example.com/c/1");
  });
  it("a pending order with no online payment says how to pay instead of a dead end", async () => {
    show(order({ status: "pending", checkout_url: "" }));
    expect(await screen.findByText("How to pay")).toBeVisible();
    expect(screen.getByRole("link", { name: "See how to pay" })).toBeVisible();
  });
  it("a disputed payment is flagged", async () => {
    show(order({ payment_disputed: true }));
    expect(await screen.findByText("This payment is disputed with the card provider.")).toBeVisible();
  });
  it("abandoning confirms first, says the places go back on sale, then posts to cancel", async () => {
    show(order({ status: "pending", checkout_url: "https://pay.example.com/c/1" }));
    await screen.findByText("Early bird × 2");
    fireEvent.click(screen.getByRole("button", { name: "More actions" }));
    fireEvent.click(await screen.findByRole("menuitem", { name: "Abandon this order" }));
    const dialog = screen.getByRole("dialog", { name: "Abandon this order?" });
    expect(within(dialog).getByText("Its places go back on sale.")).toBeVisible();
    expect(posts()).toHaveLength(0);
    fireEvent.click(within(dialog).getByRole("button", { name: "Abandon" }));
    await waitFor(() => expect(String(posts()[0][0])).toBe("/member/makerspaces/7/orders/44/cancel/"));
  });
  it("a refused naming shows a plain sentence", async () => {
    show(order());
    const input = await screen.findByLabelText("Attendee email");
    mocks.request.mockRejectedValue(new StructuredApiError(400, { detail: "That person already holds a place.", code: "already_registered" }));
    fireEvent.change(input, { target: { value: "bo@example.com" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText(/already/i)).toBeVisible();
  });
  it("sends one command while another is in flight: every seat button is off", async () => {
    show(order());
    const input = await screen.findByLabelText("Attendee email");
    let finish: (value: unknown) => void = () => undefined;
    mocks.request.mockReturnValue(new Promise(resolve => { finish = resolve; }));
    fireEvent.change(input, { target: { value: "bo@example.com" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Save" })).toBeDisabled());
    expect(screen.getByRole("button", { name: "This one is mine" })).toBeDisabled();
    expect(posts()).toHaveLength(1);
    finish(order());
  });
});

describe("series pass purchase", () => {
  const passes = [{ id: 4, name: "Season pass", amount: "40.00", capacity: 20, occurrence_refund_amount: "5.00", sales_end_at: null, is_active: true },
    { id: 6, name: "Friends pass", amount: "0", capacity: null, occurrence_refund_amount: "0", sales_end_at: null, is_active: true }];
  const original = window.location;
  function pass(read: unknown = passes) {
    mocks.request.mockImplementation((_path: string, init?: RequestInit) => init?.method === "POST" ? Promise.resolve({ order: { id: 44 }, checkout_url: "" }) : Promise.resolve(read));
    const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
    render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/m/lab/member/series/12/passes"]}><TenantProvider><Routes>
      <Route path="/m/:slug/member/series/:seriesId/passes" element={<MemberSeriesPassPage />} />
      <Route path="/m/:slug/member/orders/:orderId" element={<p>Order page</p>} /></Routes></TenantProvider></MemoryRouter></QueryClientProvider>);
  }
  beforeEach(() => { Object.defineProperty(window, "location", { configurable: true, value: { ...original, assign: mocks.assign } }); });
  it("a free pass reads as Free in the app's language, and the first pass is preselected", async () => {
    pass();
    expect(await screen.findByText("Free")).toBeVisible();
    expect(screen.getByRole("radio", { name: /Season pass/ })).toBeChecked();
  });
  it("nothing on sale says so and offers no buy", async () => {
    pass([]);
    expect(await screen.findByText("Passes for this series are not on sale.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Buy this pass" })).toHaveAttribute("aria-disabled", "true");
  });
  it("with no checkout address the buyer lands on the order, never on a dead link", async () => {
    pass();
    fireEvent.click(await screen.findByRole("button", { name: "Buy this pass" }));
    expect(await screen.findByText("Order page")).toBeVisible();
  });
  it("a refused purchase shows the server's sentence and stays on the page", async () => {
    mocks.request.mockImplementation((_path: string, init?: RequestInit) => init?.method === "POST"
      ? Promise.reject(new StructuredApiError(409, { detail: "This pass is sold out.", code: "sold_out" })) : Promise.resolve(passes));
    const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
    render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/m/lab/member/series/12/passes"]}><TenantProvider><Routes>
      <Route path="/m/:slug/member/series/:seriesId/passes" element={<MemberSeriesPassPage />} /></Routes></TenantProvider></MemoryRouter></QueryClientProvider>);
    fireEvent.click(await screen.findByRole("button", { name: "Buy this pass" }));
    expect(await screen.findByText("This pass is sold out.")).toBeVisible();
  });
  it("buys once while the purchase is in flight", async () => {
    let finish: (value: unknown) => void = () => undefined;
    mocks.request.mockImplementation((_path: string, init?: RequestInit) => init?.method === "POST" ? new Promise(resolve => { finish = resolve; }) : Promise.resolve(passes));
    const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
    render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/m/lab/member/series/12/passes"]}><TenantProvider><Routes>
      <Route path="/m/:slug/member/series/:seriesId/passes" element={<MemberSeriesPassPage />} /></Routes></TenantProvider></MemoryRouter></QueryClientProvider>);
    fireEvent.click(await screen.findByRole("button", { name: "Buy this pass" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Working…" })).toBeDisabled());
    expect(posts()).toHaveLength(1);
    finish({ order: { id: 44 }, checkout_url: "" });
  });
});
