import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { AllowedTabsContext } from "./areaOverview/allowedTabsContext";
import { PaymentsPanel } from "./PaymentsPanel";
import type { PaymentRow } from "./paymentsApi";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../lib/api")>("../../lib/api"), staffRequest }));

const refunded: PaymentRow = {
  id: 42, subject_type: "booking", subject_id: 9, subject_label: "Refunded booking", member_id: 5, member_name: "Asha Rao",
  status: "paid_online", amount: "125.00", currency: "usd", refunded_amount: "125.00", refunds: [],
  created_at: "2026-07-20T10:00:00Z", updated_at: "2026-07-20T10:00:00Z",
};

beforeEach(() => {
  staffRequest.mockReset();
  staffRequest.mockResolvedValue({ count: 1, next: null, previous: null, results: [refunded] });
});

function renderAt(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<MemoryRouter initialEntries={[path]}><AllowedTabsContext.Provider value={["members", "payments"]}>
    <QueryClientProvider client={client}><PaymentsPanel makerspaceId={7} actorActions={["view_finance", "record_payment"]} /></QueryClientProvider>
  </AllowedTabsContext.Provider></MemoryRouter>);
}

// UX-PRO-FIX-2 (DEEP-UX-3 A11): a Refunded view lists charges with money sent back, across every status.
it("offers a Refunded tab that asks the server for refunded charges of any status", async () => {
  renderAt("/m/lab/admin/payments?view=refunded&status=pending");
  await screen.findByText("Refunded booking");
  await waitFor(() => expect(staffRequest.mock.calls.some(([path]) => String(path).includes("refunded=true") && !String(path).includes("status="))).toBe(true));
  expect(screen.getByRole("link", { name: /Refunded/ })).toHaveAttribute("aria-current", "page");
});

it("leaves the refunded filter off on the other tabs", async () => {
  renderAt("/m/lab/admin/payments");
  await screen.findByText("Refunded booking");
  expect(staffRequest.mock.calls.some(([path]) => String(path).includes("refunded="))).toBe(false);
  expect(screen.getByRole("link", { name: /^Refunded/ }).getAttribute("href")).toContain("view=refunded");
});
