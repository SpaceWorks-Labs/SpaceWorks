import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async importOriginal => ({ ...await importOriginal<typeof import("../../lib/api")>(), staffRequest }));

import { DirectLoanList, type DirectLoan } from "./DirectLoanList";
import { StaffListContext } from "./StaffListContext";

const loan: DirectLoan = { id: 5, request_id: 50, public_token: "tok", status: "checked_out", target_label: "Drill",
  due_at: null, issued_by: null, items: [{ product_name: "Drill", quantity: 1 }], issue_evidence_id: 9 } as DirectLoan;
function show() {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <StaffListContext.Provider value={{ ownerName: "sm", canShare: false, makerspace: { id: 3, enabled_features: [] } }}>
      <DirectLoanList loans={[loan]} onReturn={vi.fn()} makerspaceId={3} />
    </StaffListContext.Provider></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "More actions for handout 5" }));
  fireEvent.click(screen.getByRole("menuitem", { name: "View issue photo" }));
}
beforeEach(() => { staffRequest.mockReset(); staffRequest.mockReturnValue(new Promise(() => undefined)); });
afterEach(() => { vi.restoreAllMocks(); });

it("P5-F6: the photo tab opens inside the click, before the evidence address is fetched", () => {
  const order: string[] = [];
  const tab = { opener: {}, location: { href: "" }, close: vi.fn() };
  vi.spyOn(window, "open").mockImplementation(() => { order.push("open"); return tab as unknown as Window; });
  staffRequest.mockImplementation(() => { order.push("fetch"); return new Promise(() => undefined); });
  show();
  expect(order).toEqual(["open", "fetch"]);
  expect(tab.opener).toBeNull();
});

it("P5-F6: a blocked pop-up is reported instead of silently doing nothing", async () => {
  vi.spyOn(window, "open").mockReturnValue(null);
  show();
  expect(await screen.findByText(/could not open in a new tab/)).toBeInTheDocument();
  expect(staffRequest).not.toHaveBeenCalledWith("/admin/evidence/9");
});
