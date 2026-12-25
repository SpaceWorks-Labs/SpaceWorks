import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { ShopCheckout } from "./ShopCheckout";
import type { ShopSummary } from "./shopApi";

vi.mock("../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../lib/api")>("../../lib/api"),
  tenantPublicRequest: () => new Promise(() => undefined), tenantMemberRequest: () => new Promise(() => undefined) }));
vi.mock("../members/MemberAuthPanel", () => ({ MemberAuthPanel: () => <p>Member sign in panel</p> }));

const shop = (guest_checkout: boolean): ShopSummary => ({ name: "Lab", currency: "inr", pay_online: true, guest_checkout, member_prices: false,
  policy_text: "", pickup_note: "", returns_days: 0, hold_minutes: 15, pickup_events: [] });
function show(guest: boolean) {
  const onSession = vi.fn();
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter>
    <ShopCheckout slug="lab" shop={shop(guest)} lines={[{ variantId: 11, quantity: 1, label: "Pen", price: "10.00", productSlug: "pen" }]}
      session="unknown" onSession={onSession} onPlaced={vi.fn()} path={(part = "") => `/m/lab/${part}`} /></MemoryRouter></QueryClientProvider>);
  return onSession;
}

// screens-08-r2 F1: an outage of the session check is not "signed out".
it("waits with another try where an account is needed", () => {
  const onSession = show(false);
  expect(screen.queryByText("Member sign in panel")).toBeNull();
  expect(screen.queryByRole("button", { name: /Place order|Continue to payment/ })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(onSession).toHaveBeenCalledWith("restoring");
});

it("still takes a guest order", () => {
  show(true);
  expect(screen.getByRole("button", { name: "Retry" })).toBeVisible();
  expect(screen.getByRole("button", { name: /Place order/ })).toBeVisible();
});
