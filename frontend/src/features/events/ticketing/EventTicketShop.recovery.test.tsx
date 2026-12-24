import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api";
import { EventTicketShop } from "./EventTicketShop";
import type { ReactNode } from "react";
import type { TicketShop } from "./ticketingApi";

const mocks = vi.hoisted(() => ({ member: vi.fn(), tenant: vi.fn() }));
vi.mock("../../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../../lib/api")>("../../../lib/api"),
  memberRequest: mocks.member, tenantPublicRequest: mocks.tenant }));
vi.mock("../../members/MemberAuthPanel", () => ({ MemberAuthPanel: ({ context, onAuthenticated }: { context: ReactNode; onAuthenticated: () => void }) =>
  <section aria-label="Member sign in">{context}<button type="button" onClick={onAuthenticated}>Finish sign-in</button></section> }));

const shop: TicketShop = {
  event_id: 5, orders_enabled: true, currency: "inr", booking_fee_fixed: "1.00", booking_fee_bps: 0, max_tickets_per_order: 4,
  promo_codes_enabled: true, policy: { text: "Ask us.", overridden: true, terms: { full_before_minutes: "1440", partial_before_minutes: "60", partial_percent: "50", cancellation_fee: "0" } },
  ticket_types: [
    { id: 1, name: "Early bird", amount: "10.00", audience: "public", pricing_mode: "fixed", min_amount: "0", seats_per_ticket: 1,
      min_quantity: 1, per_order_limit: 0, spots_left: 3, sold_out: false, next_tier: { name: "Regular", amount: "15.00" } },
    { id: 2, name: "Supporter", amount: "20.00", audience: "public", pricing_mode: "pwyw", min_amount: "5.00", seats_per_ticket: 1,
      min_quantity: 1, per_order_limit: 0, spots_left: null, sold_out: false, next_tier: null },
  ],
  addons: [{ id: 9, name: "T-shirt", description: "", kind: "merch", amount: "8.00", per_order_limit: 0, sold_out: false,
    variants: [{ id: 3, label: "M", sold_out: false }, { id: 4, label: "L", sold_out: true }] }],
};
const quote = { quote: { currency: "inr", subtotal: "20.00", discount_total: "0", total: "21.00", digest: "abc",
  lines: [{ component: "per_registration", label: "Per registration", quantity: "2", unit_amount: "10.00", gross: "20.00", discount: "0", net: "20.00", detail: { label: "Early bird" } },
    { component: "booking_fee", label: "Booking fee", quantity: "1", unit_amount: "1.00", gross: "1.00", discount: "0", net: "1.00", detail: {} }] },
  promo_saving: null, seats: 2, policy: shop.policy };

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><EventTicketShop makerspaceSlug="lab" makerspaceId={7} publicToken="tok"
    ordersHref={id => `/member/orders/${id}`} /></QueryClientProvider>);
}

beforeEach(() => { vi.clearAllMocks(); mocks.tenant.mockResolvedValue(shop); });

// UIUX-AUDIT-1.0.0 (UX-A): signed-out buyers and a failed shop load.
describe("event ticket shop recovery", () => {
  it("lets a signed-out buyer sign in where they are, keeping the basket", async () => {
    mocks.member.mockRejectedValueOnce(new StructuredApiError(401, { detail: "Authentication credentials were not provided." }))
      .mockResolvedValue(quote);
    show();
    fireEvent.click(await screen.findByRole("button", { name: "More Early bird" }));
    fireEvent.click(screen.getByRole("button", { name: "Review order" }));
    const panel = await screen.findByRole("region", { name: "Member sign in" });
    expect(panel).toHaveTextContent("Sign in to buy tickets. Your choices stay on this page.");
    fireEvent.click(screen.getByRole("button", { name: "Finish sign-in" }));
    fireEvent.click(screen.getByRole("button", { name: "Review order" }));
    expect(await screen.findByText("Your order")).toBeVisible();
  });

  it("offers Retry when the shop fails to load and recovers", async () => {
    mocks.tenant.mockRejectedValueOnce(new StructuredApiError(503, { detail: "Busy." })).mockResolvedValue(shop);
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Retry" }));
    expect(await screen.findByText("Early bird")).toBeVisible();
  });

  it("gives a refusal no Retry", async () => {
    mocks.tenant.mockRejectedValue(new StructuredApiError(404, { detail: "Tickets are not on sale." }));
    show();
    expect(await screen.findByText("Tickets are not on sale.")).toBeVisible();
    await waitFor(() => expect(screen.queryByRole("button", { name: "Retry" })).toBeNull());
  });
});

// screens-05-r2 F2: the same basket is one order, however often the button is pressed.
describe("a second press while the payment page opens", () => {
  const original = window.location;
  const assign = vi.fn();
  beforeEach(() => { assign.mockReset(); Object.defineProperty(window, "location", { value: { ...original, assign }, writable: true, configurable: true }); });
  afterEach(() => { Object.defineProperty(window, "location", { value: original, writable: true, configurable: true }); });
  const keys = () => mocks.member.mock.calls.filter(([path]) => !String(path).endsWith("/quote/")).map(([, init]) => init.headers["Idempotency-Key"]);
  const pressPay = async (times: number) => {
    const button = await screen.findByRole("button", { name: "Continue to payment" });
    fireEvent.click(button);
    await waitFor(() => expect(assign).toHaveBeenCalledTimes(times));
  };

  it("stays busy until the page is left, repeats the same order after Back, and a new basket gets a new key", async () => {
    mocks.member.mockImplementation((path: string) => Promise.resolve(path.endsWith("/quote/") ? quote : { order: { id: 44 }, checkout_url: "https://pay.example/x" }));
    show();
    fireEvent.click(await screen.findByRole("button", { name: "More Early bird" }));
    fireEvent.click(screen.getByRole("button", { name: "Review order" }));
    await pressPay(1);
    expect(screen.getByRole("button", { name: /Placing order/ })).toBeDisabled();
    fireEvent(window, new Event("pageshow")); // Back restored the page
    await pressPay(2);
    expect(keys()[1]).toBe(keys()[0]);
    fireEvent(window, new Event("pageshow"));
    fireEvent.click(await screen.findByRole("button", { name: "More Early bird" }));
    fireEvent.click(screen.getByRole("button", { name: "Review order" }));
    await pressPay(3);
    expect(keys()[2]).not.toBe(keys()[0]);
  });
});
