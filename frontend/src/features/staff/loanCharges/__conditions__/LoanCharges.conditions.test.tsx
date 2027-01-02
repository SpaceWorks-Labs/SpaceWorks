import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../lib/api/errors";
import { LoanChargesDisclosure, LoanChargesPanel } from "../LoanChargesPanel";
import { chargeStatus, type LoanCharges } from "../loanChargesApi";

// Lane UX-C (decisions 1089/1090), journey J12 "loan charges and waivers": charges off versus on, money in two
// currencies, translated statuses, the waive control only for an actor who may waive, and the load states.
const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

const charge = (id: number, subject_type: string, label: string, amount: string, status: string, currency = "usd") =>
  ({ id, subject_type, subject_id: 9, label, amount, currency, status, created_at: "2026-10-20T10:00:00Z" });
function payload(patch: Partial<LoanCharges> = {}): LoanCharges {
  return { request_id: 9, currency: "usd", pricing_enabled: true, charges_enabled: true, waivers_enabled: true, can_waive: true,
    charges: [charge(2, "loan_late_fee", "Late return fee", "6.00", "pending")], waivers: [], accountability: [], ...patch } as LoanCharges;
}
const show = (node = <LoanChargesPanel loan={{ id: 9, status: "returned", makerspace_id: 7 }} />) =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider>);
beforeEach(() => { api.staffRequest.mockReset(); });

describe("loan charges", () => {
  it("formats the amount through the shared formatter and the status in words", async () => {
    api.staffRequest.mockResolvedValue(payload({ currency: "jpy", charges: [charge(2, "loan_late_fee", "Late return fee", "600", "pending", "jpy")] }));
    show();
    expect(await screen.findByText(/¥600/)).toBeInTheDocument();
    expect(screen.getByText("Pending")).toBeInTheDocument();
  });

  it("maps every status to words and never shows a raw code for an unknown one", () => {
    expect(["pending", "paid_online", "paid_offline", "waived", "canceled"].map(status => chargeStatus(status)[0]))
      .toEqual(["Pending", "Paid online", "Paid in person", "Waived", "Canceled"]);
    expect(chargeStatus("on_hold")[0]).toBe("on hold");
  });

  it("offers Waive fees only to an actor the server lets waive", async () => {
    api.staffRequest.mockResolvedValue(payload({ can_waive: false }));
    show();
    expect(await screen.findByText("Late return fee")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Waive fees" })).toBeNull();
  });

  const disclosure = () => {
    const view = show(<LoanChargesDisclosure makerspaceId={7} requestId={9} />);
    const details = view.container.querySelector("details")!;
    details.open = true;
    fireEvent(details, new Event("toggle"));
    return view;
  };

  it("says loan charges are off when the space charges nothing for loans (condition B)", async () => {
    api.staffRequest.mockResolvedValue(payload({ charges_enabled: false, charges: [] }));
    disclosure();
    expect(await screen.findByText("Loan charges are off in this space.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Waive fees" })).toBeNull();
  });

  it.each([[new StructuredApiError(403, {})], [new StructuredApiError(404, {})]])("conceals a refused load (%s) with a calm line, never an error", async (error) => {
    api.staffRequest.mockRejectedValue(error);
    disclosure();
    expect(await screen.findByText("Charges are not available to you for this loan.")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("offers Try again after an outage and recovers", async () => {
    let calls = 0;
    api.staffRequest.mockImplementation(() => { calls += 1; return calls <= 3 ? Promise.reject(new StructuredApiError(503, {})) : Promise.resolve(payload()); });
    show();
    expect(await screen.findByRole("alert", {}, { timeout: 8000 })).toHaveTextContent("Couldn't load this loan's charges.");
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Late return fee")).toBeInTheDocument();
  }, 15000);
});
