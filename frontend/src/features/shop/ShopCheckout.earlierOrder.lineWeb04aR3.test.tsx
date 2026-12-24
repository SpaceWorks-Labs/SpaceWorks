/** line-web-04a-r3 F2 (= backend-B23 r3 F1): the retry key can return an earlier order in any state. A closed one holds
 *  nothing, so the basket stays and the next press orders again with a new key; a paid one is not asked to pay again. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { ShopCheckout } from "./ShopCheckout";
import type { ShopSummary } from "./shopApi";

const mocks = vi.hoisted(() => ({ tenant: vi.fn(), member: vi.fn() }));
vi.mock("../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../lib/api")>("../../lib/api"),
  tenantPublicRequest: mocks.tenant, tenantMemberRequest: mocks.member }));

const shop: ShopSummary = { name: "Lab", currency: "inr", pay_online: true, guest_checkout: true, member_prices: false,
  policy_text: "", pickup_note: "", returns_days: 0, hold_minutes: 15, pickup_events: [] };
const quote = { currency: "inr", lines: [{ variant_id: 11, label: "Pen", quantity: "1", unit_amount: "10.00", discount: "0", net: "10.00",
  tax_rate_bps: null, tax: null }], subtotal: "10.00", discount_total: "0", total: "10.00", tax_total: "0", amount_due: "10.00",
  tax_inclusive: true, discount_name: "", digest: "d1" };
const order = (status: string, paidAt: string | null = null) => ({ order: { id: 9, status, channel: "online", pickup_code: "K7Q2",
  pickup_at: "space", pickup_event_title: "", currency: "inr", subtotal: "10.00", discount_total: "0", total: "10.00", tax_total: "0",
  amount_due: "10.00", created_at: "2026-11-01T10:00:00Z", expires_at: "2026-11-01T10:15:00Z", paid_at: paidAt, ready_at: null,
  collected_at: null, lines: [], space_name: "Lab" }, checkout_url: "", status_token: "tok" });
const keys = () => mocks.tenant.mock.calls.filter(([, path]) => path.endsWith("/orders/")).map(([, , init]) => init.headers["Idempotency-Key"]);

function answers(...list: unknown[]) {
  let next = 0;
  mocks.tenant.mockImplementation((_slug: string, path: string) => {
    if (path.endsWith("/quote/")) return Promise.resolve(quote);
    if (path.endsWith("/email-code/")) return Promise.resolve(undefined);
    const answer = list[Math.min(next++, list.length - 1)];
    return answer instanceof Error ? Promise.reject(answer) : Promise.resolve(answer);
  });
}

function show() {
  const onPlaced = vi.fn();
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
    <MemoryRouter><ShopCheckout slug="lab" shop={shop} lines={[{ variantId: 11, quantity: 1, label: "Pen", price: "10.00", productSlug: "pen" }]}
      session="anonymous" onSession={vi.fn()} onPlaced={onPlaced} path={(part = "") => `/m/lab/${part}`} /></MemoryRouter></QueryClientProvider>);
  return onPlaced;
}

async function fillAndPress(times: number) {
  if (!screen.queryByLabelText("Code from the email")) {
    fireEvent.change(await screen.findByLabelText("Your name"), { target: { value: "Asha" } });
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "asha@example.com" } });
    fireEvent.click(screen.getByRole("button", { name: "Email me a code" }));
    fireEvent.change(await screen.findByLabelText("Code from the email"), { target: { value: "123456" } });
  }
  const button = screen.getByRole("button", { name: "Continue to payment" });
  await waitFor(() => expect(button).toBeEnabled());
  fireEvent.click(button);
  await waitFor(() => expect(keys()).toHaveLength(times));
}

beforeEach(() => { vi.clearAllMocks(); window.localStorage.clear(); });

it("keeps the basket when a lost answer and a reload bring back a cancelled order, then orders again with a new key", async () => {
  answers(new TypeError("Failed to fetch"), order("cancelled"), order("awaiting_payment"));
  show();
  await fillAndPress(1);
  cleanup(); // the buyer reloads the page
  const onPlaced = show();
  await fillAndPress(2);
  expect(keys()[1]).toBe(keys()[0]); // the same basket finds the earlier order
  expect(await screen.findByText(/Your earlier order was cancelled or ran out of time/)).toBeVisible();
  expect(screen.queryByText("Order placed")).toBeNull();
  expect(screen.queryByText("K7Q2")).toBeNull();
  expect(onPlaced).not.toHaveBeenCalled();
  await fillAndPress(3);
  expect(keys()[2]).not.toBe(keys()[1]);
  expect(await screen.findByText("Order placed")).toBeVisible();
  expect(onPlaced).toHaveBeenCalledTimes(1);
});

it.each(["paid", "collected"])("does not ask for payment when the earlier order is %s", async status => {
  answers(order(status, "2026-11-01T10:05:00Z"));
  show();
  await fillAndPress(1);
  expect(await screen.findByText(/already paid/)).toBeVisible();
  expect(screen.queryByText(/couldn't open the payment page|at the desk when you collect/)).toBeNull();
});
