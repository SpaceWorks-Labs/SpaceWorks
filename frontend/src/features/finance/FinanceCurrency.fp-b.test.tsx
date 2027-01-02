import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { expect, it, vi } from "vitest";

import { EventMoneySection } from "./EventMoneySection";
import type { FinanceAccess } from "./financeApi";
import { FyReceiptsSetting } from "./FyReceiptsSetting";
import { LedgerEntryForm } from "./LedgerEntryForm";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async importOriginal => ({ ...await importOriginal<object>(), staffRequest }));

const access: FinanceAccess = {
  everything: true, domains: [], machine_type_ids: null, record_domains: [],
  record_everything: true, default_currency: "usd",
};
function show(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
}

it("defaults the ledger entry to the space currency", () => {
  show(<LedgerEntryForm makerspaceId={1} access={access} onClose={vi.fn()} />);
  expect(screen.getByLabelText("Currency")).toHaveValue("usd");
});

it("defaults a new event budget to USD in a space with older INR transactions", async () => {
  staffRequest.mockResolvedValue([{ event_id: 5, event: "Open studio", currency: "inr", income: "20", refunds: "0", other_income: "0",
    expenses: "5", payouts: "5", spent: "10", budget: null, budget_left: null, net: "10" }]);
  show(<EventMoneySection makerspaceId={1} access={access} />);
  fireEvent.change(await screen.findByLabelText("Event number"), { target: { value: "5" } });
  expect(await screen.findByLabelText("Budget currency")).toHaveValue("usd");
});

it("shows a read error and hides the receipt sample when the billing policy fails", async () => {
  staffRequest.mockImplementation(async (path: string) => {
    if (path.endsWith("/financial-year")) return { current_label: "2026-27" };
    throw new Error("Billing policy unavailable");
  });
  show(<FyReceiptsSetting makerspace={{ id: 3, enabled_features: ["billing.documents"] }} />);
  expect(await screen.findByRole("alert")).toHaveTextContent("Billing policy unavailable");
  expect(screen.queryByText(/26-27\/0001/)).toBeNull();
});
