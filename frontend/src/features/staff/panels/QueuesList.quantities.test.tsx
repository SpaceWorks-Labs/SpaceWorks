import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it } from "vitest";

import type { HardwareRequest, RequestItem } from "./Queues";
import { RequestList } from "./QueuesList";

const item: RequestItem = {
  id: 1, product_id: 3, product_name: "Bench meter", storage_location: "",
  tracking_mode: "quantity", requires_asset_qr: false, requested_quantity: 5, accepted_quantity: 0,
  issued_quantity: 0, returned_quantity: 0, damaged_quantity: 0, missing_quantity: 0, needs_fix_quantity: 0,
};
function row(id: number, status: string, changes: Partial<RequestItem> = {}): HardwareRequest {
  return { id, status, requester_username: "maker", requested_for: "", return_due_at: null,
    return_reminder_sent_at: null, items: [{ ...item, ...changes }] };
}
function mount(rows: HardwareRequest[]) {
  render(<QueryClientProvider client={new QueryClient()}>
    <MemoryRouter><RequestList rows={rows} /></MemoryRouter>
  </QueryClientProvider>);
}

it("shows the request, acceptance, outstanding, and returned amounts at their respective stages", () => {
  mount([
    row(1, "pending_approval"),
    row(2, "accepted", { accepted_quantity: 4 }),
    row(3, "accepted", { accepted_quantity: 5 }),
    row(4, "issued", { accepted_quantity: 4, issued_quantity: 3 }),
    row(5, "partially_returned", { accepted_quantity: 4, issued_quantity: 3, returned_quantity: 1, damaged_quantity: 1 }),
    row(6, "returned", { accepted_quantity: 4, issued_quantity: 3, returned_quantity: 3 }),
  ]);
  const expected = ["×5", "×4 of 5 requested", "×5", "×3 out", "×1 of 3 still out", "×3 returned"];
  for (const [index, quantity] of expected.entries()) {
    const article = screen.getByRole("article", { name: `Request #${index + 1}` });
    expect(within(article).getByText(`Bench meter ${quantity}`, { exact: false })).toBeVisible();
  }
});

it("shows the issued quantity alongside the original acceptance in the detail", () => {
  mount([row(1, "issued", { accepted_quantity: 4, issued_quantity: 3 })]);
  fireEvent.click(screen.getByRole("button", { name: "More actions for request #1" }));
  fireEvent.click(screen.getByRole("menuitem", { name: "View details" }));
  expect(screen.getByText("Issued 3 of 4 accepted")).toBeVisible();
});
