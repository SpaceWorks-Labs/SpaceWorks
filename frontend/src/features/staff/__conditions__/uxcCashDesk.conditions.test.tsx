import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";
import { PaymentsPanel } from "../PaymentsPanel";
import { StaffListContext } from "../StaffListContext";
import { getStaffAccess } from "../staffAccess";

// Decision 1115 (F-23 fixed): a cashier-only desk (`record_payment`) keeps the narrow console with no Finance tab, and
// works its collection sheet, cash-in-hand hand-over and offline-payments queue from the Payments tab it already has.
const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

const space = { id: 7, enabled_modules: ["reports"], enabled_features: ["billing.collection_sheet", "billing.offline_claims"] };
const empty = { count: 0, next: null, previous: null, results: [] };
function show(actions: string[], path = "/admin/payments") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<MemoryRouter initialEntries={[path]}><QueryClientProvider client={client}>
    <StaffListContext.Provider value={{ ownerName: "dana", actorId: 42, canShare: false, actions, makerspace: space }}>
      <PaymentsPanel makerspaceId={7} actorActions={actions} />
    </StaffListContext.Provider></QueryClientProvider></MemoryRouter>);
}
beforeEach(() => {
  api.staffRequest.mockReset();
  api.staffRequest.mockImplementation((path: string, init?: RequestInit) => {
    if (init?.method === "POST" && path.endsWith("/cash-handovers")) return Promise.resolve({ entry_id: 1, collector_id: 42, amount: "300.00", currency: "inr" });
    // Handout-only desks are refused the report catalogue (224d), so the per-collector totals are not theirs to read.
    if (path.endsWith("/reports/catalog")) return Promise.reject(new StructuredApiError(403, { detail: "You do not have permission." }));
    if (path.includes("payment-settings")) return Promise.reject(new StructuredApiError(403, {}));
    return Promise.resolve(empty);
  });
});

describe("cash desk from Payments (decision 1115)", () => {
  const cashier = ["record_payment"];

  it("keeps the cashier console narrow: Payments yes, Finance no", () => {
    const tabs = getStaffAccess(cashier, false, false).allowedTabs;
    expect(tabs).toContain("payments");
    expect(tabs).not.toContain("finance");
  });

  it("offers the three cash-desk surfaces as Payments sections", async () => {
    show(cashier);
    for (const name of ["Offline payments", "Collection sheet", "Cash in hand"]) {
      expect(await screen.findByRole("link", { name: new RegExp(`^${name}`) })).toBeInTheDocument();
    }
  });

  it("opens the collection sheet in Payments", async () => {
    show(cashier, "/admin/payments?view=collection");
    expect(await screen.findByRole("button", { name: "Add pasted rows" })).toBeInTheDocument();
  });

  it("opens the offline-payments queue in Payments", async () => {
    show(cashier, "/admin/payments?view=queues");
    expect(await screen.findByText("Payers say they paid")).toBeInTheDocument();
  });

  it("lets the cashier record their own hand-over although the totals need finance access", async () => {
    show(cashier, "/admin/payments?view=cash");
    const form = await screen.findByRole("form", { name: "Record my own hand-over" });
    expect(screen.queryByText("You do not have permission.")).toBeNull();
    const record = within(form).getByRole("button", { name: "Record my hand-over" });
    expect(record).toBeDisabled();
    fireEvent.change(within(form).getByLabelText("Currency"), { target: { value: "inr" } });
    fireEvent.click(record);
    const dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText("Amount (INR)"), { target: { value: "300" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Record hand-over" }));
    await waitFor(() => expect(api.staffRequest).toHaveBeenCalledWith("/admin/makerspace/7/billing/cash-handovers", expect.objectContaining({ method: "POST" })));
    const [, init] = api.staffRequest.mock.calls.find(([path]) => String(path).endsWith("/cash-handovers"))!;
    expect(JSON.parse(init.body)).toMatchObject({ collector_id: 42, currency: "inr", amount: "300.00" });
  });

  it.each([[["manage_events"]], [["issue_request", "return_request"]]])("offers none of them without record_payment (%j)", async (actions) => {
    show(actions);
    await waitFor(() => expect(api.staffRequest).toHaveBeenCalled());
    for (const name of ["Offline payments", "Collection sheet", "Cash in hand"]) {
      expect(screen.queryByRole("link", { name: new RegExp(`^${name}`) })).toBeNull();
    }
  });

  it("hides a section whose switch is off", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<MemoryRouter><QueryClientProvider client={client}>
      <StaffListContext.Provider value={{ ownerName: "dana", actorId: 42, canShare: false, makerspace: { ...space, enabled_features: ["billing.offline_claims"] } }}>
        <PaymentsPanel makerspaceId={7} actorActions={cashier} /></StaffListContext.Provider></QueryClientProvider></MemoryRouter>);
    expect(await screen.findByRole("link", { name: /^Offline payments/ })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /^Collection sheet/ })).toBeNull();
    expect(screen.queryByRole("link", { name: /^Cash in hand/ })).toBeNull();
  });
});
