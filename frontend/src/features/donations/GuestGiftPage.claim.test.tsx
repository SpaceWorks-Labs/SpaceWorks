import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { formatDate } from "../../lib/format";
import type { GiftStatus } from "./donationsApi";
import { GuestGiftPage } from "./GuestGiftPage";

// UIUX-AUDIT-1.0.0 (UX-A): after a guest said "I've paid" offline, Pay online stayed on screen and a
// second, online payment was one click away. The default "Paid on" date is the giver's own date.
const { gift, checkout, claim } = vi.hoisted(() => ({ gift: vi.fn(), checkout: vi.fn(), claim: vi.fn() }));
vi.mock("./donationsApi", async () => ({
  ...await vi.importActual<typeof import("./donationsApi")>("./donationsApi"),
  donationsApi: { gift, checkout, claim, taxReceiptUrl: (token: string) => `/tax/${token}.pdf` },
}));
vi.mock("../members/MemberPaymentOffline", () => ({ useUpiQr: () => null }));
vi.mock("./DonationShell", () => ({ DonationShell: ({ children }: { children: ReactNode }) => <main>{children}</main> }));

const pending = {
  id: 7, amount: "750.00", currency: "inr", makerspace: "The Lab", campaign: "", status: "pending", payment_status: "pending",
  created_at: "2026-11-01T10:00:00Z", paid_at: null, receipt_number: "", receipt_note: "", donor_pan_masked: "",
  tax_receipt_number: "", checkout_url: "", status_token: "", online_available: true,
  offline: { instructions: "Pay at the desk.", upi: null, claimable: true },
} as unknown as GiftStatus;

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<MemoryRouter initialEntries={["/gift/tok"]}><QueryClientProvider client={client}>
    <Routes><Route path="/gift/:token" element={<GuestGiftPage />} /></Routes></QueryClientProvider></MemoryRouter>);
  return client;
}
afterEach(() => { gift.mockReset(); checkout.mockReset(); claim.mockReset(); });

describe("guest gift paid offline", () => {
  it("removes Pay online once the guest says they paid", async () => {
    gift.mockResolvedValue(pending);
    claim.mockResolvedValue({ id: 1, status: "submitted" });
    show();
    expect(await screen.findByRole("button", { name: "Pay online" })).toBeVisible();
    const date = screen.getByLabelText("Paid on") as HTMLInputElement;
    const today = new Date();
    expect(date.value).toBe(`${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}-${String(today.getDate()).padStart(2, "0")}`);
    fireEvent.change(screen.getByLabelText("Transaction reference (UTR)"), { target: { value: "UTR123" } });
    fireEvent.click(screen.getByRole("button", { name: "Tell the space" }));
    expect(await screen.findByText("Thanks. The space will confirm your payment and send your receipt.")).toBeVisible();
    await waitFor(() => expect(screen.queryByRole("button", { name: "Pay online" })).toBeNull());
    expect(checkout).not.toHaveBeenCalled();
  });

  // line-web-02-r8 F2: the server answers a refetch with `claimable: false` and the open claim. The thanks must stay in
  // the same status node, not unmount with GuestPaidClaim while GuestClaimNotice stays hidden by `claimed`.
  it("keeps the thanks after the gift is refetched with the open claim", async () => {
    gift.mockResolvedValue(pending);
    claim.mockResolvedValue({ id: 1, status: "submitted" });
    const client = show();
    fireEvent.change(await screen.findByLabelText("Transaction reference (UTR)"), { target: { value: "UTR123" } });
    fireEvent.click(screen.getByRole("button", { name: "Tell the space" }));
    const thanks = "Thanks. The space will confirm your payment and send your receipt.";
    const node = await screen.findByText(thanks);
    gift.mockResolvedValue({ ...pending, offline: { ...pending.offline, claimable: false, claim: { id: 1, status: "submitted",
      method: "upi", reference: "UTR123", paid_on: "2026-11-02", decision_note: "", created_at: "2026-11-02T10:00:00Z" } } });
    await act(() => client.refetchQueries({ queryKey: ["donation-link", "tok"] }));
    // TanStack notifies observers on a 0 ms timer, so let that render land before asserting.
    await act(() => new Promise(resolve => setTimeout(resolve, 0)));
    expect(gift).toHaveBeenCalledTimes(2);
    expect(screen.getByText(thanks)).toBe(node);
    expect(node).toHaveAttribute("role", "status");
    expect(screen.queryByRole("button", { name: "Pay online" })).toBeNull();
  });

  it("keeps the claim form and its input when the claim is refused", async () => {
    gift.mockResolvedValue(pending);
    claim.mockRejectedValue(new Error("offline"));
    show();
    fireEvent.change(await screen.findByLabelText("Transaction reference (UTR)"), { target: { value: "UTR123" } });
    fireEvent.click(screen.getByRole("button", { name: "Tell the space" }));
    expect(await screen.findByRole("alert")).toBeVisible();
    expect(screen.getByLabelText("Transaction reference (UTR)")).toHaveValue("UTR123");
    expect(screen.getByRole("button", { name: "Pay online" })).toBeVisible();
  });
});

// DEFECTS-UXA B2: the gift link now carries the giver's own claim (`offline.claim`), so a reload keeps the answer.
const claimRow = { id: 3, method: "upi", reference: "UTR777", paid_on: "2026-11-02", decision_note: "", created_at: "2026-11-02T10:00:00Z" };
describe("guest gift after a reload (B2 offline.claim)", () => {
  it("keeps Pay online and the claim form away while a claim is open, and says what was reported", async () => {
    gift.mockResolvedValue({ ...pending, offline: { instructions: "Pay at the desk.", upi: null, claimable: false,
      claim: { ...claimRow, status: "submitted" } } });
    show();
    expect(await screen.findByText(/You told the space you paid on .*2026.* \(reference UTR777\)/)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Pay online" })).toBeNull();
    expect(screen.queryByLabelText("Transaction reference (UTR)")).toBeNull();
  });

  it("shows the date-only paid-on day as that calendar day, not the day before", async () => {
    gift.mockResolvedValue({ ...pending, offline: { instructions: "", upi: null, claimable: false,
      claim: { ...claimRow, status: "awaiting_confirmation" } } });
    show();
    const day = formatDate(new Date(2026, 10, 2));
    expect(await screen.findByText(new RegExp(day.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")))).toBeVisible();
  });

  it("explains a rejected claim with the space's note, and lets the giver pay online or report again", async () => {
    gift.mockResolvedValue({ ...pending, offline: { instructions: "", upi: null, claimable: true,
      claim: { ...claimRow, status: "rejected", decision_note: "No transfer with that UTR." } } });
    show();
    expect(await screen.findByText(/couldn't match the payment you reported/)).toBeVisible();
    expect(screen.getByText("No transfer with that UTR.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Pay online" })).toBeVisible();
    expect(screen.getByLabelText("Transaction reference (UTR)")).toBeVisible();
  });
});
