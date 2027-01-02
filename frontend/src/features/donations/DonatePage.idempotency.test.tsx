import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../lib/api";
import { DonatePage } from "./DonatePage";
import type { DonationPage } from "./donationsApi";

// line-web-02-r2 F9 (P2-F11): one Idempotency-Key per giving intent, reused on retry, renewed when the gift changes.
const { tenantPublicRequest, memberRequest } = vi.hoisted(() => ({ tenantPublicRequest: vi.fn(), memberRequest: vi.fn() }));
vi.mock("../../lib/api", async () => ({
  ...await vi.importActual<typeof import("../../lib/api")>("../../lib/api"), tenantPublicRequest, memberRequest,
  getAccessToken: () => "member-token",
}));
vi.mock("./DonationShell", () => ({
  useDonationSpace: () => ({ slug: "lab", bootstrap: undefined, path: (part = "") => `/m/lab/${part}`, error: null, refetch: vi.fn() }),
  DonationShell: ({ title, children }: { title: string; children: ReactNode }) => <main><h1>{title}</h1>{children}</main>,
}));

const page: DonationPage = {
  makerspace: "The Lab", intro: "", currency: "inr", minimum_amount: "10.00", suggested_amounts: ["500"], campaigns: [],
  online_available: true, recurring_available: false, tax_receipts_available: false, tax_registration_number: "", guest_allowed: true,
  tax_schemes: [], tax_receipt_needs_pan: true, receipt_note: "", nonprofit: { is_nonprofit: false, legal_name: "", registration_number: "", exemptions: [] },
};
const keys = () => memberRequest.mock.calls.map(([, init]) => (init as RequestInit & { headers: Record<string, string> }).headers["Idempotency-Key"]);

afterEach(() => { memberRequest.mockReset(); tenantPublicRequest.mockReset(); });

it("a retried gift reuses its Idempotency-Key, and a changed gift gets a new one", async () => {
  tenantPublicRequest.mockResolvedValue(page);
  memberRequest.mockRejectedValue(new StructuredApiError(503, { code: "service_unavailable" }));
  render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <DonatePage /></QueryClientProvider></MemoryRouter>);
  await screen.findByRole("heading", { name: "Support The Lab" });
  fireEvent.change(screen.getByRole("textbox", { name: /Amount/ }), { target: { value: "50" } });
  const submit = screen.getByRole("button", { name: "Continue to payment" });
  fireEvent.click(submit);
  await waitFor(() => expect(memberRequest).toHaveBeenCalledTimes(1));
  await waitFor(() => expect(submit).toBeEnabled());
  fireEvent.click(submit);
  await waitFor(() => expect(memberRequest).toHaveBeenCalledTimes(2));
  await waitFor(() => expect(submit).toBeEnabled());
  fireEvent.change(screen.getByRole("textbox", { name: /Amount/ }), { target: { value: "60" } });
  fireEvent.click(screen.getByRole("button", { name: "Continue to payment" }));
  await waitFor(() => expect(memberRequest).toHaveBeenCalledTimes(3));
  const [first, retry, changed] = keys();
  expect(first).toMatch(/\S/);
  expect(retry).toBe(first);
  expect(changed).not.toBe(first);
});
