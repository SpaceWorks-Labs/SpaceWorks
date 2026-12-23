import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AllowedTabsContext } from "./areaOverview/allowedTabsContext";
import { PaymentsPanel } from "./PaymentsPanel";
import type { PaymentRow } from "./paymentsApi";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../lib/api")>("../../lib/api"), staffRequest }));

const payment: PaymentRow = {
  id: 41, subject_type: "booking", subject_id: 9, subject_label: "Laser cutter booking", member_id: 5, member_name: "Asha Rao",
  status: "pending", amount: "125.00", currency: "usd", refunded_amount: "0.00", refunds: [],
  created_at: "2026-07-20T10:00:00Z", updated_at: "2026-07-20T10:00:00Z",
};

beforeEach(() => {
  staffRequest.mockReset();
  staffRequest.mockResolvedValue({ count: 1, next: null, previous: null, results: [payment] });
});

function renderAt(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<MemoryRouter initialEntries={[path]}><AllowedTabsContext.Provider value={["members", "payments"]}>
    <QueryClientProvider client={client}><PaymentsPanel makerspaceId={7} actorActions={["view_finance", "record_payment"]} /></QueryClientProvider>
  </AllowedTabsContext.Provider></MemoryRouter>);
}

describe("Payments payer filter (DEEP-UX-3)", () => {
  it("reads one payer from the member 360 link, names them in a chip and links each payer to their activity", async () => {
    renderAt("/m/lab/admin/payments?payer=5");
    await screen.findByText("Laser cutter booking");
    await waitFor(() => expect(staffRequest.mock.calls.some(([path]) => String(path).includes("member=5"))).toBe(true));
    expect(screen.getByRole("button", { name: "Remove Payer: Asha Rao" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Asha Rao" })).toHaveAttribute("href", "/m/lab/admin/members?member=5");
  });

  it("sends the search box to the server as q", async () => {
    renderAt("/m/lab/admin/payments?q=asha");
    await screen.findByText("Laser cutter booking");
    await waitFor(() => expect(staffRequest.mock.calls.some(([path]) => String(path).includes("q=asha"))).toBe(true));
  });
});

describe("Payments row selection (line-web-01-r2 F5)", () => {
  it("names each row checkbox after the charge it selects", async () => {
    renderAt("/m/lab/admin/payments");
    expect(await screen.findByRole("checkbox", { name: "Select Laser cutter booking, charge 41" })).toBeInTheDocument();
  });
});

describe("A link to one payment (screens-01b F6)", () => {
  const payments = () => staffRequest.mock.calls.map(([path]) => String(path)).filter(path => /\/payments\?/.test(path));

  it("asks the server for that charge, says so in a chip, and lets the reader go back to every charge", async () => {
    renderAt("/m/lab/admin/payments?payment=41");
    await screen.findByText("Laser cutter booking");
    expect(payments().every(path => path.includes("id=41"))).toBe(true);
    expect(screen.getByRole("link", { name: "Paid online" }).getAttribute("href")).not.toContain("payment=");
    fireEvent.click(screen.getByRole("button", { name: "Remove Showing charge 41" }));
    await waitFor(() => expect(payments().at(-1)).not.toContain("id="));
  });
});
