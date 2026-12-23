// persona-fx-public F6 (decision 2152) and F9: neutral next steps after bring-a-guest, and what a day pass allows.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { BringAGuest } from "./BringAGuest";
import { DayPassShop } from "./DayPassShop";

const api = vi.hoisted(() => ({ sponsor: vi.fn(), sponsored: vi.fn(), offers: vi.fn() }));
vi.mock("../api", async original => {
  const actual = await original<typeof import("../api")>();
  return { ...actual, guestMemberApi: { ...actual.guestMemberApi, sponsor: api.sponsor, sponsored: api.sponsored, offers: api.offers } };
});
vi.mock("../../members/MemberAllowances", () => ({ useMemberAllowances: () => ({}), memberAllowancesKey: () => ["member", "allowances"] }));

const wrap = (node: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider>);
const empty = { count: 0, next: null, previous: null, results: [] };

beforeEach(() => { vi.clearAllMocks(); window.history.replaceState(null, "", "/"); });

describe("bring a guest", () => {
  async function invite() {
    wrap(<BringAGuest makerspaceId={7} signUpHref="/m/lab/member?mode=signup" />);
    fireEvent.change(await screen.findByLabelText("Guest's e-mail"), { target: { value: "friend@example.test" } });
    fireEvent.click(screen.getByRole("button", { name: "Bring guest" }));
    return screen.findByText("If this person can be your guest, their pass appears below.");
  }

  it("gives neutral next steps and the sign-up page when no new pass appears", async () => {
    api.sponsored.mockResolvedValue(empty);
    api.sponsor.mockResolvedValue({ detail: "If this person can be your guest, their pass appears below." });
    await invite();
    const guidance = await screen.findByText(/Not listed below\? They may need to create an account first, or they can come to the desk\./);
    expect(guidance).toHaveTextContent("Share the sign-up page:");
    expect(screen.getByRole("link", { name: /\/m\/lab\/member\?mode=signup$/ })).toHaveAttribute("href", "/m/lab/member?mode=signup");
    // Never a reason: nothing says the address has no account, belongs to a minor or hit a limit.
    expect(guidance.textContent).not.toMatch(/no account|doesn't have|minor|under 1|limit|not found/i);
  });

  it("stays quiet when the new pass is listed", async () => {
    let count = 0;
    api.sponsored.mockImplementation(async () => count ? { count, next: null, previous: null,
      results: [{ id: 1, status: "issued", holder_name: "Friend", holder_email: "friend@example.test", valid_from: "2026-12-23T00:00:00Z", valid_until: "2026-12-23T23:00:00Z" }] } : empty);
    api.sponsor.mockImplementation(async () => { count = 1; return { detail: "If this person can be your guest, their pass appears below." }; });
    await invite();
    await screen.findByText("Friend");
    expect(screen.queryByText(/Not listed below\?/)).toBeNull();
  });
});

describe("day pass shop", () => {
  it("has the anchor the public page links to and says what each pass allows", async () => {
    api.offers.mockResolvedValue([{ id: 3, name: "Workshop day", amount: "10.00", currency: "EUR", entitlements: { borrow: "on_site", machines: "supervised" } }]);
    window.history.replaceState(null, "", "/m/lab/member#day-passes");
    const view = wrap(<DayPassShop makerspaceId={7} paymentsHref="/m/lab/member/payments" />);
    expect(await screen.findByText("On site only, due back by the end of the pass · Supervised use in an instructor's session")).toBeInTheDocument();
    expect(view.container.querySelector("section#day-passes")).not.toBeNull();
    expect(screen.getByRole("heading", { name: "Day passes" })).toHaveFocus();
  });
});
