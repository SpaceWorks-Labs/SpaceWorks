/** line-web-04a-r2 F10: online payment expected, but no usable checkout address came back. Nothing unsafe opens, and the
 *  page says the payment did not open and how long the order is held, instead of "pay at the desk" as if settled. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterAll, beforeEach, expect, it, vi } from "vitest";

import { ShopCheckout } from "./ShopCheckout";
import type { ShopSummary } from "./shopApi";

const mocks = vi.hoisted(() => ({ tenant: vi.fn(), member: vi.fn() }));
vi.mock("../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../lib/api")>("../../lib/api"),
  tenantPublicRequest: mocks.tenant, tenantMemberRequest: mocks.member }));

const realLocation = window.location;
const assign = vi.fn();
beforeEach(() => {
  vi.clearAllMocks();
  Object.defineProperty(window, "location", { value: { ...realLocation, assign }, writable: true });
});
afterAll(() => { Object.defineProperty(window, "location", { value: realLocation, writable: true }); });

const shop: ShopSummary = { name: "Lab", currency: "inr", pay_online: true, guest_checkout: false, member_prices: false,
  policy_text: "", pickup_note: "", returns_days: 0, hold_minutes: 30, pickup_events: [] };
const quote = { currency: "inr", lines: [{ variant_id: 11, label: "Tee", quantity: "1", unit_amount: "20.00", discount: "0", net: "20.00",
  tax_rate_bps: null, tax: null }], subtotal: "20.00", discount_total: "0", total: "20.00", tax_total: "0", amount_due: "20.00",
  tax_inclusive: true, discount_name: "", digest: "d1" };
const order = { id: 9, status: "awaiting_payment", channel: "online", pickup_code: "K7Q2", pickup_at: "space", pickup_event_title: "",
  currency: "inr", subtotal: "20.00", discount_total: "0", total: "20.00", tax_total: "0", amount_due: "20.00",
  created_at: "2026-11-01T10:00:00Z", expires_at: "2026-11-01T10:30:00Z", paid_at: null, ready_at: null, collected_at: null,
  lines: [], space_name: "Lab" };

it.each(["javascript:alert(1)", ""])("does not navigate and says the payment page did not open (checkout_url %j)", async checkoutUrl => {
  mocks.member.mockImplementation((_slug: string, path: string) => Promise.resolve(path.endsWith("/quote/") ? quote
    : { order, checkout_url: checkoutUrl, status_token: "" }));
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
    <MemoryRouter><ShopCheckout slug="lab" shop={shop} lines={[{ variantId: 11, quantity: 1, label: "Tee", price: "20.00", productSlug: "tee" }]}
      session="authenticated" onSession={vi.fn()} onPlaced={vi.fn()} path={(part = "") => `/m/lab/${part}`} /></MemoryRouter>
  </QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Continue to payment" }));
  expect(await screen.findByText("K7Q2")).toBeVisible();
  expect(assign).not.toHaveBeenCalled();
  // A member pays online from their payments page (line-web-04a-r3 F1), or at the desk, before the hold ends.
  expect(screen.getByText(/^We couldn't open the payment page\. Your order is held until .+\. Pay online from your payments page or at the desk before then\.$/)).toBeVisible();
  expect(screen.queryByText(/at the desk when you collect/)).toBeNull();
});
