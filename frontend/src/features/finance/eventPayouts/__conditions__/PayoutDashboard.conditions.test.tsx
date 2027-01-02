import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../lib/api/errors";
import { PayoutDashboard } from "../PayoutDashboard";
// The real answer; `backend/tests/answer_contracts/test_payouts.py` proves it.
import answer from "../../../../../../backend/tests/answer_contracts/fixtures/payout-dashboard.json";

// Lane UX-C (decisions 1089/1090), journey J8 "reimbursements and payouts": the finance dashboard under the
// server-answer states, several currencies (a zero-decimal one too) and the session-only
// refusal. Mocked at `staffRequest`.
const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <PayoutDashboard scope={{ actorId: 1, makerspaceId: 2 }} /></QueryClientProvider>);
beforeEach(() => { api.staffRequest.mockReset(); });

describe("payout dashboard", () => {
  it("lists each currency separately, through the shared formatter, never summed", async () => {
    api.staffRequest.mockResolvedValue(answer);
    show();
    expect(await screen.findByText("INR")).toBeInTheDocument();
    expect(screen.getByText("JPY")).toBeInTheDocument();
    expect(screen.getByText("₹5,000.00")).toBeInTheDocument();
    expect(screen.getAllByText("¥150,000").length).toBe(2);
  });

  it("shows the empty state", async () => {
    api.staffRequest.mockResolvedValue({ ...answer, currencies: [] });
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
      .mockResolvedValue(answer);
    show();
    expect(await screen.findByText("The finance dashboard could not be loaded.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /retry|try again/i }));
    expect(await screen.findByText("INR")).toBeInTheDocument();
  });
});
