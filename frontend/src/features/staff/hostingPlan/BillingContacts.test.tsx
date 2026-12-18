import { StructuredApiError } from "../../../lib/api/errors";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { BillingContacts } from "./BillingContacts";
import type { HostingInvoice } from "../platformSpaces/plansApi";

const h = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", () => ({ staffRequest: h.request }));
beforeEach(() => { h.request.mockReset(); });

it("uses named authorized contacts, saves only selected IDs and refetches the invoice", async () => {
  h.request.mockResolvedValue({});
  const invoice = { id: 5, number: "INV-5", billing_contact_ids: [2],
    billing_contact_options: [{ id: 2, name: "Local Manager" }, { id: 3, name: "Finance Reviewer" }] } as HostingInvoice;
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidated = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}><BillingContacts makerspaceId={7} invoice={invoice} /></QueryClientProvider>);
  fireEvent.click(screen.getByRole("checkbox", { name: "Finance Reviewer" }));
  fireEvent.click(screen.getByRole("button", { name: "Save billing contacts" }));
  await waitFor(() => expect(h.request).toHaveBeenCalledWith("/admin/makerspace/7/hosting-invoices", {
    method: "PATCH", body: JSON.stringify({ invoice_id: 5, billing_contact_ids: [2, 3] }),
  }));
  await waitFor(() => expect(invalidated).toHaveBeenCalledWith({ queryKey: ["space-hosting-invoices", 7] }));
});

it("shows a reauthentication refusal without claiming success", async () => {
  const refusal = new StructuredApiError(403, { code: "recent_reauth_required", detail: "Confirm your identity" });
  h.request.mockRejectedValue(refusal);
  const invoice = { id: 5, number: "INV-5", billing_contact_ids: [], billing_contact_options: [] } as unknown as HostingInvoice;
  const client = new QueryClient();
  render(<QueryClientProvider client={client}><BillingContacts makerspaceId={7} invoice={invoice} /></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "Save billing contacts" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Confirm your identity");
  expect(screen.queryByRole("status")).not.toBeInTheDocument();
  expect(client.getMutationCache().getAll()[0].state.error).toBe(refusal);
  expect({ status: refusal.status, code: refusal.code }).toEqual({ status: 403, code: "recent_reauth_required" });
  expect(h.request).toHaveBeenCalledTimes(1);
});
