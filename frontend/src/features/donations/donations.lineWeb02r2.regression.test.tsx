import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import type { QueryState } from "../../components/ui";
import { StructuredApiError } from "../../lib/api";
import { DonatePage } from "./DonatePage";
import { donationKeys, giveError, type DonationPage } from "./donationsApi";

const { tenantPublicRequest } = vi.hoisted(() => ({ tenantPublicRequest: vi.fn() }));
vi.mock("../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../lib/api")>("../../lib/api"), tenantPublicRequest }));
vi.mock("./DonationShell", () => ({
  useDonationSpace: () => ({ slug: "lab", bootstrap: undefined, path: (part = "") => `/m/lab/${part}`, error: null, refetch: vi.fn() }),
  DonationShell: ({ title, children }: { title: string; state: QueryState; children: ReactNode }) => <main><h1>{title}</h1>{children}</main>,
}));

const page: DonationPage = {
  makerspace: "The Lab", intro: "", currency: "inr", minimum_amount: "10.00", suggested_amounts: ["500"],
  campaigns: [{ id: 4, kind: "campaign", name: "New laser", slug: "laser", description: "", goal_amount: "10000.00",
    raised_amount: "2500.00", currency: "inr", starts_at: null, ends_at: null, supporter_count: 0, supporters: [] }],
  online_available: true, recurring_available: false, tax_receipts_available: false, tax_registration_number: "", guest_allowed: true,
  tax_schemes: [], tax_receipt_needs_pan: true, receipt_note: "", nonprofit: { is_nonprofit: false, legal_name: "", registration_number: "", exemptions: [] },
};
beforeEach(() => { tenantPublicRequest.mockReset().mockResolvedValue(page); });

it("P2-F19 defaults to the featured campaign and keeps a deliberate choice across a refetch", async () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<MemoryRouter initialEntries={["/donate/campaign/laser"]}><QueryClientProvider client={client}>
    <Routes><Route path="/donate/campaign/:campaign" element={<DonatePage />} /></Routes></QueryClientProvider></MemoryRouter>);
  const laser = await screen.findByRole("radio", { name: /New laser/ });
  expect(laser).toBeChecked();
  fireEvent.click(screen.getByRole("radio", { name: "Wherever it helps most" }));
  expect(screen.getByRole("radio", { name: "Wherever it helps most" })).toBeChecked();
  act(() => { client.setQueryData(donationKeys.page("lab"), { ...page, campaigns: [{ ...page.campaigns[0], raised_amount: "3000.00" }] }); });
  expect(screen.getByRole("radio", { name: "Wherever it helps most" })).toBeChecked();
  expect(screen.getByRole("radio", { name: /New laser/ })).not.toBeChecked();
});

it("P2-F10 shows translated copy for donor errors, never raw server field text", () => {
  const raw = new StructuredApiError(400, { donor_email: ["Enter a valid email address."], detail: "IntegrityError at /donations" });
  const shown = giveError(raw);
  // screens-07 F3: a refused field gets our own translated sentence for that field, still never the server's text.
  expect(shown).toMatch(/^Enter a valid email address, like name@/);
  expect(shown).not.toMatch(/IntegrityError/);
  expect(giveError(new StructuredApiError(400, { unknown_field: ["Raw text."], detail: "IntegrityError" }))).toBe("Something went wrong. Try again.");
  expect(giveError(new TypeError("Failed to fetch"))).toBe("Something went wrong. Try again.");
});
