import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../lib/api/errors";
import { PayoutDashboard } from "../PayoutDashboard";

// Lane UX-C (decisions 1089/1090), journey J8 "reimbursements and payouts": the finance dashboard under the
// server-answer states, several currencies (a zero-decimal one too), missing provider data and the session-only
// refusal. Mocked at `staffRequest`.
const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

const totals = (currency: string, over: object = {}) => ({ currency, pool_minor: 500000, awarded_minor: 200000, claimed_minor: 150000,
  approved_minor: 120000, paid_minor: 100000, awaiting_payout_minor: 20000, awaiting_payout_count: 2,
  claim_ageing: [{ label: "0-7 days", count: 1, amount_minor: 20000 }], ...over });
const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <PayoutDashboard scope={{ actorId: 1, makerspaceId: 2 }} /></QueryClientProvider>);
beforeEach(() => { api.staffRequest.mockReset(); });

describe("payout dashboard", () => {
  it("lists each currency separately, through the shared formatter, never summed", async () => {
    api.staffRequest.mockResolvedValue({ currencies: [totals("INR"), totals("JPY", { pool_minor: 150000, awaiting_payout_count: 0 })], pool_provider_available: true });
    show();
    expect(await screen.findByText("INR")).toBeInTheDocument();
    expect(screen.getByText("JPY")).toBeInTheDocument();
    expect(screen.getAllByText("₹5,000.00").length).toBeGreaterThan(0);
    expect(screen.getAllByText("¥150,000").length).toBeGreaterThan(0);
    expect(screen.getByText("2 obligations awaiting payout")).toBeInTheDocument();
    expect(screen.getByText("0 obligations awaiting payout")).toBeInTheDocument();
  });

  it("says what is unavailable instead of showing blanks", async () => {
    api.staffRequest.mockResolvedValue({ currencies: [totals("EUR", { pool_minor: null, claim_ageing: null })], pool_provider_available: false });
    show();
    expect(await screen.findByText(/Event budget information is unavailable/)).toBeInTheDocument();
    expect(screen.getByText("Claim ageing is unavailable.")).toBeInTheDocument();
    expect(screen.getByText("Unavailable")).toBeInTheDocument();
  });

  it("shows the empty state", async () => {
    api.staffRequest.mockResolvedValue({ currencies: [], pool_provider_available: true });
    show();
    expect(await screen.findByText("No reimbursement balances yet.")).toBeInTheDocument();
  });

  it("explains the session-only refusal without the raw code and without Retry", async () => {
    api.staffRequest.mockRejectedValue(new StructuredApiError(403, { detail: "Payout money needs a full sign-in session.", code: "full_session_required" }));
    show();
    expect(await screen.findByText("Payout money needs a full sign-in session.")).toBeInTheDocument();
    expect(screen.queryByText(/full_session_required/)).toBeNull();
    expect(screen.queryByRole("button", { name: /retry|try again/i })).toBeNull();
  });

  it("offers Retry on an outage and recovers", async () => {
    api.staffRequest.mockRejectedValueOnce(new StructuredApiError(503, {}))
      .mockResolvedValue({ currencies: [totals("USD")], pool_provider_available: true });
    show();
    expect(await screen.findByText("The finance dashboard could not be loaded.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /retry|try again/i }));
    expect(await screen.findByText("USD")).toBeInTheDocument();
  });
});
