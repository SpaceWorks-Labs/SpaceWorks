import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { apiError } from "../../../lib/api/errors";
import { ShopCheckout } from "../ShopCheckout";
import { ShopGuestPayOnline } from "../ShopGuestPayOnline";
import { shopKeys, type ShopBuyerOrder, type ShopSummary } from "../shopApi";

// Decisions 1121-1123: a guest's two shop edits (pay an order online again, place an order), refusals in plain words.
const mocks = vi.hoisted(() => ({ tenant: vi.fn(), member: vi.fn() }));
vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), tenantPublicRequest: mocks.tenant, tenantMemberRequest: mocks.member }));

const wrapper = (node: React.ReactNode, queries = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })) =>
  ({ queries, ...render(<QueryClientProvider client={queries}><MemoryRouter>{node}</MemoryRouter></QueryClientProvider>) });
const assign = vi.fn();
beforeEach(() => { mocks.tenant.mockReset(); Object.defineProperty(window, "location", { configurable: true, value: { ...window.location, assign } }); });
afterEach(() => { assign.mockReset(); });

describe("paying an order online again (ShopGuestPayOnline)", () => {
  const order = (status: string, due = "100.00") => ({ id: 9, status, amount_due: due } as unknown as ShopBuyerOrder);
  const show = (o = order("awaiting_payment"), payOnline = true) => wrapper(<ShopGuestPayOnline slug="lab" token="tok" order={o} payOnline={payOnline} />);
  it("opens the provider's checkout once and keeps the button busy while the browser leaves", async () => {
    mocks.tenant.mockResolvedValue({ checkout_url: "https://pay.example/c" });
    show();
    fireEvent.click(screen.getByRole("button", { name: "Pay online" }));
    await waitFor(() => expect(assign).toHaveBeenCalledWith("https://pay.example/c"));
    expect(screen.getByRole("button", { name: "Opening payment…" })).toBeDisabled();
    expect(mocks.tenant).toHaveBeenCalledTimes(1);
  });
  it("a second click while the first is in flight sends nothing more", async () => {
    mocks.tenant.mockReturnValue(new Promise(() => undefined));
    show();
    fireEvent.click(screen.getByRole("button", { name: "Pay online" }));
    fireEvent.click(await screen.findByRole("button", { name: "Opening payment…" }));
    expect(mocks.tenant).toHaveBeenCalledTimes(1);
  });
  it("an order that can no longer be paid hides the button, says why, and refreshes the order", async () => {
    mocks.tenant.mockRejectedValue(apiError(409, { code: "order_not_payable" }));
    const queries = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
    const spy = vi.spyOn(queries, "invalidateQueries");
    wrapper(<ShopGuestPayOnline slug="lab" token="tok" order={order("awaiting_payment")} payOnline />, queries);
    fireEvent.click(screen.getByRole("button", { name: "Pay online" }));
    expect(await screen.findByRole("alert")).toBeVisible();
    await waitFor(() => expect(spy).toHaveBeenCalledWith({ queryKey: shopKeys.status("lab", "tok") }));
    expect(screen.queryByRole("button", { name: "Pay online" })).toBeNull();
  });
  it("a paid order, an order with nothing due, or a shop without online payment shows no button", () => {
    const first = show(order("paid"));
    expect(screen.queryByRole("button", { name: "Pay online" })).toBeNull();
    first.unmount();
    const second = show(order("awaiting_payment", "0"));
    expect(screen.queryByRole("button", { name: "Pay online" })).toBeNull();
    second.unmount();
    show(order("awaiting_payment"), false);
    expect(screen.queryByRole("button", { name: "Pay online" })).toBeNull();
  });
});

describe("placing an order (ShopCheckout)", () => {
  const shop: ShopSummary = { name: "Lab", currency: "inr", pay_online: false, guest_checkout: true, member_prices: false, policy_text: "Policy text.", pickup_note: "", returns_days: 0,
    hold_minutes: null, pickup_events: [] };
  const quote = { currency: "inr", lines: [{ variant_id: 11, label: "Pen", quantity: "2", unit_amount: "50.00", discount: "0", net: "100.00", tax_rate_bps: null, tax: null }],
    subtotal: "100.00", discount_total: "0", total: "100.00", tax_total: "0", amount_due: "100.00", tax_inclusive: true, discount_name: "", digest: "d1" };
  const lines = [{ variantId: 11, quantity: 2, label: "Pen", price: "50.00", productSlug: "pen" }];
  const keys = () => mocks.tenant.mock.calls.filter(([, path]) => path.endsWith("/orders/")).map(([, , init]) => init.headers["Idempotency-Key"]);
  async function fillAndPlace() {
    wrapper(<ShopCheckout slug="lab" shop={shop} lines={lines} session="anonymous" onSession={vi.fn()} onPlaced={vi.fn()} path={(part = "") => `/m/lab/${part}`} />);
    fireEvent.change(await screen.findByLabelText("Your name"), { target: { value: "Asha" } });
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "asha@example.com" } });
    fireEvent.click(screen.getByRole("button", { name: "Email me a code" }));
    fireEvent.change(await screen.findByLabelText("Code from the email"), { target: { value: "123456" } });
    await waitFor(() => expect(screen.getByRole("button", { name: "Place order, pay at the desk" })).toBeEnabled());
    fireEvent.click(screen.getByRole("button", { name: "Place order, pay at the desk" }));
  }
  // The server stores nothing for a refused order, so the retry keeps its key (backend-B23 r2 F3): an earlier try whose
  // answer was lost may have placed the order, and only the same key finds it. A changed basket gets a new key.
  it("a refused order says what happened in plain words, nothing is cleared, and a retry keeps its key", async () => {
    mocks.tenant.mockImplementation((_slug: string, path: string) => {
      if (path.endsWith("/quote/")) return Promise.resolve(quote);
      if (path.endsWith("/email-code/")) return Promise.resolve(undefined);
      return Promise.reject(apiError(409, { code: "shop_closed" }));
    });
    await fillAndPlace();
    expect(await screen.findByText("The shop is closed right now.")).toBeVisible();
    expect(screen.getByLabelText("Your name")).toHaveValue("Asha");
    fireEvent.click(screen.getByRole("button", { name: "Place order, pay at the desk" }));
    await waitFor(() => expect(keys()).toHaveLength(2));
    expect(keys()[1]).toBe(keys()[0]);
  });
});
