// persona-fx-public r3 F1: the return page shows only the payment that was just made.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const finance = vi.hoisted(() => ({ payLinkRequest: vi.fn() }));
const shopRestart = vi.hoisted(() => vi.fn());
vi.mock("./financeApi", () => finance);
vi.mock("../shop/shopApi", async (importOriginal) => ({ ...await importOriginal<typeof import("../shop/shopApi")>(), restartGuestCheckout: shopRestart }));

import { StructuredApiError } from "../../lib/api";
import { GIFT_CHECKOUT_KEY, PAY_LINK_CHECKOUT_KEY, SHOP_CHECKOUT_KEY, payLinkAtCheckout } from "../../lib/checkoutReturn";
import { rememberGiftCheckout } from "../donations/giftCheckout";
import { ShopGuestPayOnline } from "../shop/ShopGuestPayOnline";
import { PayLinkPage } from "./PayLinkPage";
import { rememberCheckoutToken } from "./PayLinkComplete";

const linkA = { makerspace: "Lab", label: "Workshop fee", amount: "50.00", currency: "eur", status: "paid_online",
  expires_at: "2026-12-31T00:00:00Z", online_available: false, upi: null, instructions: "", claim: null, claimable: false,
  makerspace_slug: "lab", reference: "#42", attempt: "att-A" };

const client = () => new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
function at(path: string) {
  return render(<QueryClientProvider client={client()}><MemoryRouter initialEntries={[path]}><Routes>
    <Route path="/pay/:token" element={<PayLinkPage />} /></Routes></MemoryRouter></QueryClientProvider>);
}

beforeEach(() => { vi.resetAllMocks(); window.sessionStorage.clear(); });
afterEach(() => vi.unstubAllGlobals());

describe("the payment return page", () => {
  it("pay link A, then a guest shop order in the same tab: the shop's return shows no part of A", async () => {
    rememberCheckoutToken("tok-A");
    const assign = vi.fn();
    vi.stubGlobal("location", { ...window.location, assign });
    shopRestart.mockResolvedValue({ checkout_url: "https://checkout.example.test/shop" });
    render(<QueryClientProvider client={client()}><MemoryRouter><ShopGuestPayOnline slug="lab" token="order-9" payOnline
      order={{ status: "awaiting_payment", amount_due: "12.00" } as never} /></MemoryRouter></QueryClientProvider>);
    fireEvent.click(screen.getByRole("button", { name: /pay online/i }));
    await waitFor(() => expect(assign).toHaveBeenCalledWith("https://checkout.example.test/shop"));
    expect(window.sessionStorage.getItem(PAY_LINK_CHECKOUT_KEY)).toBeNull();
    vi.unstubAllGlobals();
    cleanup();
    finance.payLinkRequest.mockResolvedValue(linkA);
    at("/pay/complete?attempt=att-SHOP&checkout=success");
    expect(screen.getByRole("link", { name: "Back to your order" })).toHaveAttribute("href", "/m/lab/shop/order/order-9");
    expect(screen.queryByText(/Reference/)).toBeNull();
    expect(screen.queryByText(/50/)).toBeNull();
    expect(finance.payLinkRequest).not.toHaveBeenCalled();
    expect(window.sessionStorage.getItem(SHOP_CHECKOUT_KEY)).toBeNull();
  });

  it("a second person in the same tab, returning from another charge, sees no amount or reference", async () => {
    rememberCheckoutToken("tok-A");
    finance.payLinkRequest.mockResolvedValue(linkA);
    at("/pay/complete?attempt=att-OTHER&checkout=success");
    expect(await screen.findByText("If your payment went through, the space has it on record. You can close this page.")).toBeVisible();
    expect(screen.queryByText(/Reference/)).toBeNull();
    expect(screen.queryByText(/Paid/)).toBeNull();
  });

  it("another tab without an entry shows the neutral page", () => {
    at("/pay/complete?attempt=att-A&checkout=success");
    expect(screen.getByText("If your payment went through, the space has it on record. You can close this page.")).toBeVisible();
    expect(finance.payLinkRequest).not.toHaveBeenCalled();
  });

  it("decision 2300: a reload in the same tab still shows the receipt; after 30 minutes, neutral words", async () => {
    const start = Date.parse("2026-12-24T10:00:00Z");
    const now = vi.spyOn(Date, "now").mockReturnValue(start);
    rememberCheckoutToken("tok-A");
    finance.payLinkRequest.mockResolvedValue(linkA);
    at("/pay/complete?attempt=att-A&checkout=success");
    expect(await screen.findByText("Reference #42")).toBeVisible();
    cleanup();
    now.mockReturnValue(start + 29 * 60 * 1000);
    at("/pay/complete?attempt=att-A&checkout=success"); // the reload
    expect(await screen.findByText("Reference #42")).toBeVisible();
    cleanup();
    finance.payLinkRequest.mockClear();
    now.mockReturnValue(start + 31 * 60 * 1000);
    at("/pay/complete?attempt=att-A&checkout=success");
    expect(screen.getByText("If your payment went through, the space has it on record. You can close this page.")).toBeVisible();
    expect(screen.queryByText(/Reference/)).toBeNull();
    expect(finance.payLinkRequest).not.toHaveBeenCalled();
    now.mockRestore();
  });

  it("a charge waived or cancelled meanwhile is not 'being confirmed'", async () => {
    rememberCheckoutToken("tok-A");
    finance.payLinkRequest.mockResolvedValue({ ...linkA, status: "canceled", reference: null });
    at("/pay/complete?attempt=att-A&checkout=success");
    expect(await screen.findByText("This charge no longer needs paying. If you were charged, contact the space.")).toBeVisible();
    expect(screen.queryByText(/being confirmed/)).toBeNull();
    expect(screen.getByRole("link", { name: "Go to Lab" })).toBeInTheDocument();
  });

  it("a load that failed for now offers Try again, which loads the receipt", async () => {
    rememberCheckoutToken("tok-A");
    finance.payLinkRequest.mockRejectedValueOnce(new StructuredApiError(503, { detail: "down" })).mockResolvedValue(linkA);
    at("/pay/complete?attempt=att-A&checkout=success");
    expect(await screen.findByText("Your payment may still have gone through. Try again in a moment.")).toBeVisible();
    expect(screen.queryByText(/being confirmed/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Reference #42")).toBeVisible();
  });

  it("each new checkout forgets the kind left before it", () => {
    rememberCheckoutToken("tok-A");
    rememberGiftCheckout("gift-1");
    expect(window.sessionStorage.getItem(PAY_LINK_CHECKOUT_KEY)).toBeNull();
    rememberCheckoutToken("tok-B");
    expect(window.sessionStorage.getItem(GIFT_CHECKOUT_KEY)).toBeNull();
    expect(payLinkAtCheckout()).toBe("tok-B");
  });
});
