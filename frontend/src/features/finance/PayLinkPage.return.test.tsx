import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { PayLinkPage } from "./PayLinkPage";

const finance = vi.hoisted(() => ({ payLinkRequest: vi.fn() }));
vi.mock("./financeApi", () => finance);

const link = {
  makerspace: "Lab", label: "Shop order", amount: "1200.00", currency: "jpy", status: "pending",
  expires_at: "2026-12-01T00:00:00Z", online_available: true,
  upi: null, instructions: "", claim: null, claimable: false,
};

function mount(path: string) {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
    <MemoryRouter initialEntries={[path]}><Routes><Route path="/pay/:token" element={<PayLinkPage />} /></Routes></MemoryRouter>
  </QueryClientProvider>);
}

beforeEach(() => { vi.resetAllMocks(); window.sessionStorage.clear(); });

// UIUX-AUDIT-1.0.0 (UX-A): the checkout return page offered only "Close", which browsers ignore on a tab
// the script did not open, and Pay online re-enabled while the browser was leaving for checkout.
describe("PayLinkPage return and redirect", () => {
  it.each(["cancelled", "success"])("gives the %s return page a real way on", (outcome) => {
    mount(`/pay/complete?checkout=${outcome}`);
    expect(screen.getByRole("link", { name: "Go home" })).toHaveAttribute("href", "/");
    expect(screen.queryByRole("button", { name: "Close" })).toBeNull();
  });

  it("tells a cancelled guest where to pay again", () => {
    mount("/pay/complete?checkout=cancelled");
    expect(screen.getByText(/Use the link in your email to pay online again/)).toBeVisible();
  });

  it("keeps Pay online busy while the browser leaves for checkout", async () => {
    const assign = vi.fn();
    Object.defineProperty(window, "location", { value: { ...window.location, assign }, writable: true });
    finance.payLinkRequest.mockImplementation((path: string) => Promise.resolve(path.endsWith("/checkout") ? { checkout_url: "https://pay.example/s" } : link));
    mount("/pay/tok123");
    fireEvent.click(await screen.findByRole("button", { name: "Pay online" }));
    await waitFor(() => expect(assign).toHaveBeenCalledWith("https://pay.example/s"));
    expect(screen.getByRole("button", { name: /Opening checkout/ })).toBeDisabled();
    expect(finance.payLinkRequest.mock.calls.filter(([path]) => String(path).endsWith("/checkout"))).toHaveLength(1);
  });
});
