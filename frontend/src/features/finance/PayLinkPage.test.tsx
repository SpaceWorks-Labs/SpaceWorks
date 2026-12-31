import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../lib/api";
import { PayLinkPage } from "./PayLinkPage";
import { rememberCheckoutToken } from "./PayLinkComplete";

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

describe("PayLinkPage", () => {
  it("tells somebody who has an account by now to sign in, with the same words for every ended link", async () => {
    finance.payLinkRequest.mockRejectedValue(new StructuredApiError(404, { code: "pay_link_invalid" }));
    mount("/pay/tok");
    expect(await screen.findByText("If you have an account, sign in to see and pay your charges. Otherwise ask the space for a new link.")).toBeVisible();
  });
  it("does not thank a payer whose checkout was cancelled", () => {
    mount("/pay/complete?checkout=cancelled");
    expect(screen.getByText("Payment cancelled")).toBeVisible();
    expect(screen.queryByText("Thank you")).toBeNull();
    expect(finance.payLinkRequest).not.toHaveBeenCalled();
  });

  it("thanks a payer whose checkout succeeded", () => {
    mount("/pay/complete?checkout=success");
    expect(screen.getByText("Thank you")).toBeVisible();
  });

  it("shows the amount in the currency's own digits (JPY has none)", async () => {
    finance.payLinkRequest.mockResolvedValue(link);
    mount("/pay/tok123");
    expect(await screen.findByText(/Pay .*1,200(?!\.)/)).toBeVisible();
  });

  it("says the space is closed when a checkout is refused with 423", async () => {
    finance.payLinkRequest.mockImplementation(async (path: string) => {
      if (path.endsWith("/checkout")) throw new StructuredApiError(423, { detail: "raw server words", code: "tenant_migration_quiesced" });
      return link;
    });
    mount("/pay/tok123");
    fireEvent.click(await screen.findByRole("button", { name: "Pay online" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This space is being moved and accepts no changes for a short while");
  });

  it("explains why online payment was refused while an offline payment awaits staff", async () => {
    finance.payLinkRequest.mockImplementation(async (path: string) => {
      if (path.endsWith("/checkout")) throw new StructuredApiError(409, { detail: "x", code: "payment_settlement_pending" });
      return link;
    });
    mount("/pay/tok123");
    fireEvent.click(await screen.findByRole("button", { name: "Pay online" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Wait for them to confirm it before paying again");
  });

  it("says a cancelled or waived charge no longer needs paying rather than calling it settled", async () => {
    finance.payLinkRequest.mockResolvedValue({ ...link, status: "canceled" });
    mount("/pay/tok123");
    expect(await screen.findByText("This charge no longer needs paying.")).toBeVisible();
  });
});

describe("persona-fx-public F10", () => {
  it("says when an open link must be paid by", async () => {
    finance.payLinkRequest.mockResolvedValue(link);
    mount("/pay/tok");
    const due = await screen.findByText(/^Pay by /);
    expect(due.closest("time")).toHaveAttribute("dateTime", "2026-12-01T00:00:00Z");
  });

  it("a settled charge shows what was paid, a reference, and a way back to the space", async () => {
    finance.payLinkRequest.mockResolvedValue({ ...link, status: "paid_online", makerspace_slug: "lab", reference: "#42" });
    mount("/pay/tok");
    expect(await screen.findByText(/^Paid .+ for Shop order\. Nothing more to pay\.$/)).toBeVisible();
    expect(screen.getByText("Reference #42")).toBeVisible();
    expect(screen.queryByText(/^Pay by /)).toBeNull();
    expect(screen.getByRole("link", { name: "Go to Lab" })).toHaveAttribute("href", "/m/lab");
  });
});

describe("persona-fx-public r2 F4", () => {
  it("a settled link is headed Paid, never Pay", async () => {
    finance.payLinkRequest.mockResolvedValue({ ...link, status: "paid_offline", makerspace_slug: "lab", reference: "#42" });
    mount("/pay/tok");
    expect(await screen.findByRole("heading", { level: 1, name: /^Paid / })).toBeVisible();
    expect(screen.queryByRole("heading", { name: /^Pay / })).toBeNull();
  });

  it("after paying online, the return page shows the amount, the reference and the way back to the space", async () => {
    const assign = vi.fn();
    vi.stubGlobal("location", { ...window.location, assign });
    finance.payLinkRequest.mockImplementation(async (path: string) => path.endsWith("/checkout") ? { checkout_url: "https://checkout.example.test/s" } : link);
    mount("/pay/tok");
    fireEvent.click(await screen.findByRole("button", { name: "Pay online" }));
    await waitFor(() => expect(assign).toHaveBeenCalledWith("https://checkout.example.test/s"));
    vi.unstubAllGlobals();
    cleanup();
    finance.payLinkRequest.mockResolvedValue({ ...link, status: "paid_online", makerspace_slug: "lab", reference: "#42", attempt: "att-tok" });
    mount("/pay/complete?attempt=att-tok&checkout=success");
    expect(await screen.findByText("Reference #42")).toBeVisible();
    expect(screen.getByRole("link", { name: "Go to Lab" })).toHaveAttribute("href", "/m/lab");
    expect(finance.payLinkRequest).toHaveBeenLastCalledWith("tok");
  });

  it("while the provider is still confirming, offers Refresh and the way back", async () => {
    rememberCheckoutToken("tok");
    finance.payLinkRequest.mockResolvedValue({ ...link, makerspace_slug: "lab", attempt: "att-tok" });
    mount("/pay/complete?attempt=att-tok&checkout=success");
    expect(await screen.findByRole("button", { name: "Refresh" })).toBeInTheDocument();
    expect(screen.getByText("Your payment is being confirmed by the provider. You can close this page.")).toBeVisible();
    expect(screen.getByRole("link", { name: "Go to Lab" })).toBeInTheDocument();
  });

  it("after a cancelled checkout, offers the way back to the payment", async () => {
    rememberCheckoutToken("tok");
    finance.payLinkRequest.mockResolvedValue({ ...link, attempt: "att-tok" });
    mount("/pay/complete?attempt=att-tok&checkout=cancelled");
    expect(await screen.findByRole("link", { name: "Back to the payment" })).toHaveAttribute("href", "/pay/tok");
  });
});
