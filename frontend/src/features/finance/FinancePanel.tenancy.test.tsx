import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { FinancePanel } from "./FinancePanel";
import { StaffListContext } from "../staff/StaffListContext";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async () => {
  const actual = await vi.importActual<typeof import("../../lib/api")>("../../lib/api");
  return { ...actual, staffRequest };
});

const access = { everything: false, domains: ["inventory", "loans"], machine_type_ids: null, record_domains: [], record_everything: false };
function show(orgDerived: boolean) {
  staffRequest.mockImplementation((path: string) => Promise.resolve(path.includes("/finance/access") ? access
    : { start: "2026-01-01", end: "2026-10-31", rows: [] }));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<MemoryRouter><QueryClientProvider client={client}>
    <StaffListContext.Provider value={{ ownerName: "sam", canShare: false, orgDerived }}>
      <FinancePanel makerspace={{ id: 1, enabled_modules: [], enabled_features: ["finance.ledger"] }} canViewFinance canRecordPayment={false} />
    </StaffListContext.Provider></QueryClientProvider></MemoryRouter>);
}

describe("FinancePanel tenancy (UI-TENANCY P2-9)", () => {
  it("does not offer the membership-scoped By area view to organization-derived access", async () => {
    show(true);
    expect(await screen.findByRole("tab", { name: "Income and spending" })).toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: "By area" })).not.toBeInTheDocument();
  });
  it("keeps By area for a local member", async () => {
    show(false);
    expect(await screen.findByRole("tab", { name: "By area" })).toBeInTheDocument();
  });
});
