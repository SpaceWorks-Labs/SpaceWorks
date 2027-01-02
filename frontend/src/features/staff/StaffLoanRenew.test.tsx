import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { StaffLoanRenew } from "./StaffLoanRenew";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../lib/api", () => ({ staffRequest: request }));

it("renews through the staff route and refreshes queues and timeline", async () => {
  request.mockResolvedValue({ renewal_count: 1 });
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}><StaffLoanRenew makerspaceId={7} requestId={12} /></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "Renew loan" }));
  await waitFor(() => expect(request).toHaveBeenCalledWith("/admin/makerspace/7/loans/12/renew", { method: "POST", body: "{}",
    headers: { "Idempotency-Key": expect.stringMatching(/^[0-9a-f-]{36}$/) } }));
  await waitFor(() => {
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["active", 7] });
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["direct-loans", 7] });
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["request-timeline", 12] });
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["ledger", 7] });
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["ledger", "all"] });
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["dashboard", 7] });
  });
});

// UI-EDIT-A (decision 1121): each renewal refusal says why and what staff can do instead, never the English detail.
it.each([
  ["renewal_limit", /reached its renewal limit\. Change the due date instead/],
  ["request_waiting", /Another borrower is waiting/],
  ["loan_not_active", /Only a loan that is out with a due date/],
])("explains a %s refusal in staff words", async (code, copy) => {
  const { StructuredApiError } = await import("../../lib/api/errors");
  request.mockRejectedValue(new StructuredApiError(400, { code: [code], detail: ["Server English."] }));
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { mutations: { retry: false } } })}><StaffLoanRenew makerspaceId={7} requestId={12} /></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "Renew loan" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(copy);
  expect(screen.queryByText(/Server English/)).not.toBeInTheDocument();
});

it("says that the loan was renewed (screens-01b F34)", async () => {
  request.mockResolvedValue({ renewal_count: 1 });
  const { ToastHost } = await import("../../components/ui/ToastHost");
  render(<QueryClientProvider client={new QueryClient()}><StaffLoanRenew makerspaceId={7} requestId={12} /><ToastHost /></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "Renew loan" }));
  expect(await screen.findByText("Loan renewed.")).toBeInTheDocument();
});
