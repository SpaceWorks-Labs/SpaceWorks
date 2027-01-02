import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../lib/api";
import { DonatePage } from "./DonatePage";
import { giveError, type DonationPage, type GiftStatus } from "./donationsApi";
import { GuestGiftPage } from "./GuestGiftPage";
import { GuestPaidClaim } from "./GuestPaidClaim";
import { PayLinkPage } from "../finance/PayLinkPage";
import { rememberGiftCheckout } from "./giftCheckout";

const api = vi.hoisted(() => ({ page: vi.fn(), sendCode: vi.fn(), give: vi.fn(), gift: vi.fn(), checkout: vi.fn(), claim: vi.fn(),
  taxReceiptUrl: () => "/tax.pdf" }));
vi.mock("./donationsApi", async () => ({ ...await vi.importActual<typeof import("./donationsApi")>("./donationsApi"), donationsApi: api }));
vi.mock("../members/MemberPaymentOffline", () => ({ useUpiQr: () => null }));
vi.mock("./DonationShell", () => ({
  useDonationSpace: () => ({ slug: "lab", bootstrap: undefined, path: (part = "") => `/m/lab/${part}`, error: null, refetch: vi.fn() }),
  DonationShell: ({ children }: { children: ReactNode }) => <main>{children}</main>,
}));

const page = { makerspace: "The Lab", intro: "", currency: "inr", minimum_amount: "10.00", suggested_amounts: ["500"], campaigns: [],
  online_available: true, recurring_available: false, tax_receipts_available: false, tax_registration_number: "", guest_allowed: true,
  tax_schemes: [], tax_receipt_needs_pan: true, receipt_note: "",
  nonprofit: { is_nonprofit: false, legal_name: "", registration_number: "", exemptions: [] } } as unknown as DonationPage;
const pending = { id: 7, amount: "750.00", currency: "inr", makerspace: "The Lab", campaign: "", status: "pending", payment_status: "pending",
  created_at: "2026-11-01T10:00:00Z", paid_at: null, receipt_number: "", receipt_note: "", donor_pan_masked: "", tax_receipt_number: "",
  checkout_url: "", status_token: "", online_available: true, offline: null } as unknown as GiftStatus;
const wrap = (node: ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider>);
const backFromCache = () => {
  const event = new Event("pageshow");
  Object.defineProperty(event, "persisted", { value: true });
  act(() => { window.dispatchEvent(event); });
};

beforeEach(() => {
  window.sessionStorage.clear();
  Object.values(api).forEach(fn => { if ("mockReset" in fn) fn.mockReset(); });
  api.page.mockResolvedValue(page);
  api.sendCode.mockResolvedValue(undefined);
  Object.defineProperty(window, "location", { configurable: true, value: { ...window.location, assign: vi.fn() } });
});

async function fillGuest() {
  wrap(<MemoryRouter><DonatePage /></MemoryRouter>);
  fireEvent.click(await screen.findByRole("button", { name: "₹500.00" }));
  fireEvent.change(screen.getByLabelText("Your name"), { target: { value: "Grace" } });
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: "grace@example.test" } });
  fireEvent.click(screen.getByRole("button", { name: "Email me a code" }));
  fireEvent.change(await screen.findByLabelText("Code from the email"), { target: { value: "111111" } });
}

// F3: the commonest slip of a guest giver used to end in "Something went wrong. Try again."
it("says on the code box that the code is wrong, and puts the giver there", async () => {
  await fillGuest();
  api.give.mockRejectedValue(new StructuredApiError(400, { email_code: ["This code is invalid or expired."] }));
  fireEvent.click(screen.getByRole("button", { name: "Continue to payment" }));
  const code = screen.getByLabelText("Code from the email");
  await waitFor(() => expect(code).toHaveAccessibleDescription("That code is wrong or has expired. Check the newest email, or send a new code."));
  expect(code).toHaveFocus();
  expect(screen.queryByText("Something went wrong. Try again.")).toBeNull();
});

it.each([["claim_exists", "Transaction reference (UTR)", /already been reported/], ["claim_reference_invalid", "Transaction reference (UTR)", /6 to 35 letters, digits or hyphens/],
  ["claim_date_invalid", "Paid on", /can't be in the future/]])("puts a %s refusal on its input", async (code, label, words) => {
  api.claim.mockRejectedValue(new StructuredApiError(409, { code, detail: "raw" }));
  wrap(<GuestPaidClaim token="tok" />);
  fireEvent.change(screen.getByLabelText("Transaction reference (UTR)"), { target: { value: "UTR1" } });
  fireEvent.click(screen.getByRole("button", { name: "Tell the space" }));
  await waitFor(() => expect(screen.getByLabelText(label)).toHaveAccessibleDescription(words));
});

it("keeps the general sentence for a refusal it does not know", () => {
  expect(giveError(new StructuredApiError(400, { surprise: ["raw"] }))).toBe("Something went wrong. Try again.");
});

// F16: Back restored the page with the button still disabled.
it("lets a giver try again after coming back from the hosted checkout", async () => {
  await fillGuest();
  api.give.mockResolvedValue({ ...pending, checkout_url: "https://pay.example/s" });
  fireEvent.click(screen.getByRole("button", { name: "Continue to payment" }));
  await waitFor(() => expect(window.location.assign).toHaveBeenCalledWith("https://pay.example/s"));
  expect(screen.getByRole("button", { name: "Continue to payment" })).toBeDisabled();
  backFromCache();
  await waitFor(() => expect(screen.getByRole("button", { name: "Continue to payment" })).toBeEnabled());
  fireEvent.click(screen.getByRole("button", { name: "Continue to payment" }));
  await waitFor(() => expect(api.give).toHaveBeenCalledTimes(2));
  // The same gift: its key replays it on the server, so nobody pays twice.
  expect(api.give.mock.calls[1][2]).toBe(api.give.mock.calls[0][2]);
});

it("reads the gift again and offers Pay online after coming back", async () => {
  api.gift.mockResolvedValue(pending);
  api.checkout.mockResolvedValue({ ...pending, checkout_url: "https://pay.example/s" });
  wrap(<MemoryRouter initialEntries={["/gift/tok"]}><Routes><Route path="/gift/:token" element={<GuestGiftPage />} /></Routes></MemoryRouter>);
  fireEvent.click(await screen.findByRole("button", { name: "Pay online" }));
  await waitFor(() => expect(window.location.assign).toHaveBeenCalled());
  backFromCache();
  await waitFor(() => expect(screen.getByRole("button", { name: "Pay online" })).toBeEnabled());
  expect(api.gift).toHaveBeenCalledTimes(2);
});

afterEach(() => { vi.useRealTimers(); });

// screens-07 r2 F6: the default was the giver's own day, which the server refuses while the space is still in yesterday.
it("fills in the space's own day, never a later one", () => {
  vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-24T22:30:00Z") });
  wrap(<GuestPaidClaim token="tok" timeZone="Europe/Berlin" />);
  expect(screen.getByLabelText("Paid on")).toHaveValue("2026-12-24");
  expect(screen.getByLabelText("Paid on")).toHaveAttribute("max", "2026-12-24");
});
it("fills in tomorrow for a space that is already there", () => {
  vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-24T22:30:00Z") });
  wrap(<GuestPaidClaim token="tok" timeZone="Asia/Tokyo" />);
  expect(screen.getByLabelText("Paid on")).toHaveValue("2026-12-25");
});

// screens-07 r2 F5: after the provider's checkout there was no way back to the gift, and it never updated.
const at = (path: string) => wrap(<MemoryRouter initialEntries={[path]}><Routes><Route path="/pay/:token" element={<PayLinkPage />} />
  <Route path="/donate/gift/:token" element={<GuestGiftPage />} /></Routes></MemoryRouter>);

it.each(["cancelled", "success"])("leads back to the gift after a %s checkout", (outcome) => {
  rememberGiftCheckout("tok:1");
  at(`/pay/complete?checkout=${outcome}`);
  expect(screen.getByRole("link", { name: "Back to your gift" })).toHaveAttribute("href", "/donate/gift/tok%3A1");
});

it("says the payment is being confirmed and shows the settled gift after Refresh", async () => {
  rememberGiftCheckout("tok");
  const claimable = { ...pending, offline: { instructions: "", upi: null, claim: null, claimable: true } };
  api.gift.mockResolvedValueOnce(claimable).mockResolvedValue({ ...pending, status: "paid" });
  at("/donate/gift/tok");
  const refresh = await screen.findByRole("button", { name: "Refresh" });
  expect(screen.queryByText("Already paid?")).toBeNull();
  fireEvent.click(refresh);
  expect(await screen.findByText("Thank you. Your gift has been received.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Refresh" })).toBeNull();
});

it("offers the offline report again to a giver who did not pay online", async () => {
  rememberGiftCheckout("tok");
  api.gift.mockResolvedValue({ ...pending, offline: { instructions: "", upi: null, claim: null, claimable: true } });
  at("/donate/gift/tok");
  fireEvent.click(await screen.findByRole("button", { name: "I didn't pay online" }));
  expect(await screen.findByText("Already paid?")).toBeVisible();
});

it("does not speak of a confirmation after a cancelled checkout", async () => {
  rememberGiftCheckout("tok");
  at("/pay/complete?checkout=cancelled").unmount();
  api.gift.mockResolvedValue(pending);
  at("/donate/gift/tok");
  expect(await screen.findByRole("button", { name: "Pay online" })).toBeVisible();
  expect(screen.queryByRole("button", { name: "Refresh" })).toBeNull();
});
