import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { ShopCheckout } from "./ShopCheckout";
import type { ShopSummary } from "./shopApi";
import type { MemberSession } from "./useShopSpace";

vi.mock("../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../lib/api")>("../../lib/api"),
  tenantPublicRequest: (_slug: string, path: string) => path.endsWith("/email-code/") ? Promise.resolve() : new Promise(() => undefined), tenantMemberRequest: () => new Promise(() => undefined) }));
vi.mock("../members/MemberAuthPanel", () => ({ MemberAuthPanel: () => <p>Member sign in panel</p> }));

const shop = (guest_checkout: boolean): ShopSummary => ({ name: "Lab", currency: "inr", pay_online: true, guest_checkout, member_prices: false,
  policy_text: "", pickup_note: "", returns_days: 0, hold_minutes: 15, pickup_events: [] });
function show(guest: boolean) {
  const onSession = vi.fn();
  render(page(guest, "unknown", onSession));
  return onSession;
}
const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
function page(guest: boolean, session: MemberSession, onSession = vi.fn()) {
  return <QueryClientProvider client={client}><MemoryRouter>
    <ShopCheckout slug="lab" shop={shop(guest)} lines={[{ variantId: 11, quantity: 1, label: "Pen", price: "10.00", productSlug: "pen" }]}
      session={session} onSession={onSession} onPlaced={vi.fn()} path={(part = "") => `/m/lab/${part}`} /></MemoryRouter></QueryClientProvider>;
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

it("keeps the typed details and the code box while it asks again (screens-08-r3 F4)", async () => {
  const view = render(page(true, "unknown"));
  fireEvent.change(screen.getByLabelText("Your name"), { target: { value: "Asha" } });
  fireEvent.change(screen.getByLabelText(/^Email/), { target: { value: "asha@example.com" } });
  fireEvent.click(screen.getByRole("button", { name: "Email me a code" }));
  fireEvent.change(await screen.findByLabelText("Code from the email"), { target: { value: "123456" } });
  for (const session of ["restoring", "unknown", "anonymous"] as const) {
    view.rerender(page(true, session));
    expect(screen.getByLabelText("Your name")).toHaveValue("Asha");
    expect(screen.getByLabelText("Code from the email")).toHaveValue("123456");
    expect(screen.queryByText("Checking your sign-in…")).toBeNull();
  }
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});

it("shows the loader only before the first answer", () => {
  render(page(true, "restoring"));
  expect(screen.queryByLabelText("Your name")).toBeNull();
});
