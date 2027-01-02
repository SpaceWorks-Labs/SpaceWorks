import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../lib/api";
import { AddonOnlyShop } from "../AddonOnlyShop";
import { EventTicketShop } from "../EventTicketShop";
import type { TicketShop } from "../ticketingApi";

// UIEB-REST: the event ticket shop and the add-on-only shop (quote -> place order -> checkout), by state and refusal.
const mocks = vi.hoisted(() => ({ member: vi.fn(), tenant: vi.fn(), assign: vi.fn() }));
vi.mock("../../../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../../../lib/api")>("../../../../lib/api"),
  memberRequest: mocks.member, tenantPublicRequest: mocks.tenant }));
vi.mock("../../../members/MemberAuthPanel", () => ({ MemberAuthPanel: () => <p>Sign in panel</p> }));

const shop: TicketShop = {
  event_id: 5, orders_enabled: true, currency: "inr", booking_fee_fixed: "0", booking_fee_bps: 0, max_tickets_per_order: 4,
  promo_codes_enabled: true, policy: { text: "", overridden: false, terms: null },
  ticket_types: [{ id: 1, name: "Early bird", amount: "10.00", audience: "public", pricing_mode: "fixed", min_amount: "0", seats_per_ticket: 1,
    min_quantity: 1, per_order_limit: 0, spots_left: 3, sold_out: false, next_tier: null },
  { id: 2, name: "Gold", amount: "50.00", audience: "public", pricing_mode: "fixed", min_amount: "0", seats_per_ticket: 1,
    min_quantity: 1, per_order_limit: 0, spots_left: 0, sold_out: true, next_tier: null }],
  addons: [{ id: 9, name: "T-shirt", description: "", kind: "merch", amount: "8.00", per_order_limit: 0, sold_out: false, variants: [] }],
};
const quote = (total: string) => ({ quote: { currency: "inr", subtotal: total, discount_total: "0", total, digest: "dg", lines: [] },
  promo_saving: null, seats: 1, policy: shop.policy });
const lastBody = (index: number) => JSON.parse(mocks.member.mock.calls[index][1].body);

function client() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return { queryClient, invalidate: vi.spyOn(queryClient, "invalidateQueries") };
}
function showShop(data: TicketShop = shop) {
  mocks.tenant.mockResolvedValue(data);
  const { queryClient, invalidate } = client();
  render(<QueryClientProvider client={queryClient}><EventTicketShop makerspaceSlug="lab" makerspaceId={7} publicToken="tok"
    ordersHref={id => `/member/orders/${id}`} /></QueryClientProvider>);
  return invalidate;
}
function showAddons(approval = true) {
  mocks.tenant.mockImplementation((_slug: string, path: string) => Promise.resolve(path.endsWith("/tickets/") ? shop : { registration_requires_approval: approval }));
  const { queryClient, invalidate } = client();
  const view = render(<QueryClientProvider client={queryClient}><AddonOnlyShop makerspaceSlug="lab" makerspaceId={7} publicToken="tok"
    ordersHref={id => `/member/orders/${id}`} /></QueryClientProvider>);
  return { invalidate, view };
}
async function chooseTicket() { fireEvent.click(await screen.findByRole("button", { name: "More Early bird" })); }

beforeEach(() => {
  mocks.member.mockReset(); mocks.tenant.mockReset(); mocks.assign.mockReset();
  Object.defineProperty(window, "location", { configurable: true, value: { ...window.location, assign: mocks.assign } });
});

describe("event ticket shop by ticket state", () => {
  it("a sold-out ticket offers no stepper and Review order stays off until something is chosen", async () => {
    showShop();
    expect(await screen.findByText("Sold out")).toBeVisible();
    expect(screen.queryByRole("button", { name: "More Gold" })).toBeNull();
    expect(screen.getByRole("button", { name: "Review order" })).toBeDisabled();
  });
  it("a shop that is not available says so in an alert instead of an empty page", async () => {
    mocks.tenant.mockRejectedValue(new StructuredApiError(404, { detail: "Not found.", code: "order_not_payable" }));
    const { queryClient } = client();
    render(<QueryClientProvider client={queryClient}><EventTicketShop makerspaceSlug="lab" makerspaceId={7} publicToken="tok" ordersHref={() => "/x"} /></QueryClientProvider>);
    expect(await screen.findByRole("alert")).toHaveTextContent("This event does not take ticket orders.");
  });
  it("a free order confirms with no payment step and goes to the order page", async () => {
    mocks.member.mockImplementation((path: string) => Promise.resolve(path.endsWith("/quote/") ? quote("0") : { order: { id: 44 }, checkout_url: "" }));
    showShop();
    await chooseTicket();
    fireEvent.click(screen.getByRole("button", { name: "Review order" }));
    fireEvent.click(await screen.findByRole("button", { name: "Confirm order" }));
    await waitFor(() => expect(mocks.assign).toHaveBeenCalledWith("/member/orders/44"));
  });
  it("a paid order with a checkout link sends the buyer to the provider", async () => {
    mocks.member.mockImplementation((path: string) => Promise.resolve(path.endsWith("/quote/") ? quote("10.00") : { order: { id: 44 }, checkout_url: "https://pay.example.com/c/1" }));
    showShop();
    await chooseTicket();
    fireEvent.click(screen.getByRole("button", { name: "Review order" }));
    fireEvent.click(await screen.findByRole("button", { name: "Continue to payment" }));
    await waitFor(() => expect(mocks.assign).toHaveBeenCalledWith("https://pay.example.com/c/1"));
  });
});

describe("event ticket shop refusals", () => {
  it("already_registered names the blocker and the way out", async () => {
    mocks.member.mockRejectedValue(new StructuredApiError(409, { detail: "x", code: "already_registered" }));
    showShop();
    await chooseTicket();
    fireEvent.click(screen.getByRole("button", { name: "Review order" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("You already have a place here. Untick “One of these is for me” to buy for others.");
  });
  it("price_changed on payment drops the quote, says so, and asks for a fresh review", async () => {
    mocks.member.mockImplementation((path: string) => path.endsWith("/quote/") ? Promise.resolve(quote("10.00"))
      : Promise.reject(new StructuredApiError(409, { detail: "x", code: "price_changed" })));
    showShop();
    await chooseTicket();
    fireEvent.click(screen.getByRole("button", { name: "Review order" }));
    fireEvent.click(await screen.findByRole("button", { name: "Continue to payment" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The price changed. Review the new total before paying.");
    expect(screen.getByRole("button", { name: "Review order" })).toBeEnabled();
    expect(screen.queryByRole("button", { name: "Continue to payment" })).toBeNull();
  });
  it("an access code the event does not know is refused in plain words and keeps what was typed", async () => {
    mocks.tenant.mockResolvedValueOnce(shop).mockRejectedValueOnce(new StructuredApiError(400, { detail: "x", code: "access_code_invalid" }));
    const { queryClient } = client();
    render(<QueryClientProvider client={queryClient}><EventTicketShop makerspaceSlug="lab" makerspaceId={7} publicToken="tok" ordersHref={() => "/x"} /></QueryClientProvider>);
    fireEvent.click(await screen.findByText("Have a code?"));
    const field = screen.getByLabelText("Access code");
    fireEvent.change(field, { target: { value: "NOPE" } });
    fireEvent.click(screen.getByRole("button", { name: "Unlock" }));
    expect(await screen.findByText("That access code is not valid for this event.")).toBeVisible();
    expect(field).toHaveValue("NOPE");
  });
  it("a refusal that is not typed falls back to the server's own sentence, never an empty alert", async () => {
    mocks.member.mockRejectedValue(new StructuredApiError(400, { detail: "Ticket sales have closed for this event." }));
    showShop();
    await chooseTicket();
    fireEvent.click(screen.getByRole("button", { name: "Review order" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Ticket sales have closed for this event.");
  });
});

describe("event ticket shop fresh data and submit guard", () => {
  it("changing the basket after a quote drops the quote so the buyer never pays an old total", async () => {
    mocks.member.mockResolvedValue(quote("10.00"));
    showShop();
    await chooseTicket();
    fireEvent.click(screen.getByRole("button", { name: "Review order" }));
    await screen.findByRole("button", { name: "Continue to payment" });
    fireEvent.click(screen.getByRole("button", { name: "More Early bird" }));
    expect(screen.queryByRole("button", { name: "Continue to payment" })).toBeNull();
    fireEvent.click(screen.getByLabelText("One of these is for me"));
    expect(screen.getByRole("button", { name: "Review order" })).toBeEnabled();
  });
  it("the quote carries the buyer's choices and the order carries the shown digest", async () => {
    mocks.member.mockImplementation((path: string) => Promise.resolve(path.endsWith("/quote/") ? quote("10.00") : { order: { id: 44 }, checkout_url: "" }));
    showShop();
    await chooseTicket();
    fireEvent.change(screen.getByLabelText(/Emails of the other people/), { target: { value: "bo@example.com, cy@example.com" } });
    fireEvent.click(screen.getByLabelText("One of these is for me"));
    fireEvent.click(screen.getByRole("button", { name: "Review order" }));
    fireEvent.click(await screen.findByRole("button", { name: "Continue to payment" }));
    await waitFor(() => expect(mocks.assign).toHaveBeenCalled());
    expect(lastBody(0)).toMatchObject({ buyer_attends: false, attendees: ["bo@example.com", "cy@example.com"] });
    expect(lastBody(1).digest).toBe("dg");
  });
  it("sends one quote and one order however often the buttons are pressed", async () => {
    let finishQuote: (value: unknown) => void = () => undefined;
    let finishOrder: (value: unknown) => void = () => undefined;
    mocks.member.mockImplementation((path: string) => new Promise(resolve => { if (path.endsWith("/quote/")) finishQuote = resolve; else finishOrder = resolve; }));
    showShop();
    await chooseTicket();
    const review = screen.getByRole("button", { name: "Review order" });
    fireEvent.click(review);
    await waitFor(() => expect(screen.getByRole("button", { name: /Pricing/ })).toBeDisabled());
    fireEvent.click(screen.getByRole("button", { name: /Pricing/ }));
    expect(mocks.member).toHaveBeenCalledTimes(1);
    finishQuote(quote("10.00"));
    fireEvent.click(await screen.findByRole("button", { name: "Continue to payment" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /Placing order/ })).toBeDisabled());
    fireEvent.click(screen.getByRole("button", { name: /Placing order/ }));
    expect(mocks.member).toHaveBeenCalledTimes(2);
    finishOrder({ order: { id: 44 }, checkout_url: "" });
  });
  it("role: the shop is for the buyer alone, so it shows no staff controls", async () => {
    showShop();
    await screen.findByText("Early bird");
    expect(screen.queryByRole("button", { name: /edit|delete|refund/i })).toBeNull();
  });
});

describe("add-ons for a confirmed place", () => {
  it("an event without review, or with no add-ons, renders nothing", async () => {
    const { view } = showAddons(false);
    await waitFor(() => expect(mocks.tenant).toHaveBeenCalled());
    expect(view.container).toBeEmptyDOMElement();
  });
  it("addon_unavailable names the blocker and the buyer stays on the add-on choice", async () => {
    mocks.member.mockRejectedValue(new StructuredApiError(409, { detail: "x", code: "addon_unavailable" }));
    showAddons();
    fireEvent.click(await screen.findByRole("button", { name: "More T-shirt" }));
    fireEvent.click(screen.getByRole("button", { name: "Review add-ons" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("One of the add-ons is not available.");
    expect(screen.getByRole("button", { name: "Review add-ons" })).toBeEnabled();
  });
  it("price_changed on payment drops the quote and sends the buyer back to review", async () => {
    mocks.member.mockImplementation((path: string) => path.endsWith("/quote/") ? Promise.resolve(quote("8.00"))
      : Promise.reject(new StructuredApiError(409, { detail: "x", code: "price_changed" })));
    showAddons();
    fireEvent.click(await screen.findByRole("button", { name: "More T-shirt" }));
    fireEvent.click(screen.getByRole("button", { name: "Review add-ons" }));
    fireEvent.click(await screen.findByRole("button", { name: "Continue to payment" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The price changed. Review the new total before paying.");
    expect(screen.getByRole("button", { name: "Review add-ons" })).toBeEnabled();
  });
  it("an add-on order sells no seat and names nobody, and its digest is the one shown", async () => {
    mocks.member.mockImplementation((path: string) => Promise.resolve(path.endsWith("/quote/") ? quote("8.00") : { order: { id: 51 }, checkout_url: "" }));
    showAddons();
    fireEvent.click(await screen.findByRole("button", { name: "More T-shirt" }));
    fireEvent.click(screen.getByRole("button", { name: "Review add-ons" }));
    fireEvent.click(await screen.findByRole("button", { name: "Continue to payment" }));
    await waitFor(() => expect(mocks.assign).toHaveBeenCalledWith("/member/orders/51"));
    expect(lastBody(0)).toMatchObject({ tickets: [], buyer_attends: false, attendees: [] });
    expect(lastBody(1).digest).toBe("dg");
  });
  it("sends one quote while the first is in flight", async () => {
    mocks.member.mockReturnValue(new Promise(() => undefined));
    showAddons();
    fireEvent.click(await screen.findByRole("button", { name: "More T-shirt" }));
    fireEvent.click(screen.getByRole("button", { name: "Review add-ons" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /Pricing/ })).toBeDisabled());
    fireEvent.click(screen.getByRole("button", { name: /Pricing/ }));
    expect(mocks.member).toHaveBeenCalledTimes(1);
  });
});
