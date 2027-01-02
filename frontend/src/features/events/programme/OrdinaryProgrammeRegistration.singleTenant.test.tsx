import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

// UIUX-AUDIT-1.0.0 (UX-A): the "Tickets and certificates" next step after registering went to
// /m/<slug>/member/events/history, a route that does not exist on a single-tenant frontend.
const { memberRequest } = vi.hoisted(() => ({ memberRequest: vi.fn() }));
vi.mock("../../../lib/api", async () => {
  const actual = await vi.importActual<typeof import("../../../lib/api")>("../../../lib/api");
  return { ...actual, memberRequest };
});
vi.mock("../../../lib/tenant", async () => {
  const actual = await vi.importActual<typeof import("../../../lib/tenant")>("../../../lib/tenant");
  return { ...actual, useOptionalTenant: () => ({ mode: "single", slug: "lab", loading: false }),
    useTenant: () => ({ mode: "single", slug: "lab", loading: false, bootstrap: { charges_tracked: {} } }) };
});

import { OrdinaryProgrammeRegistration } from "./OrdinaryProgrammeRegistration";
import type { ProgrammeContext } from "../contracts/types";

const context = {
  makerspace: { id: 1, slug: "lab", name: "Lab" }, event: { id: 9, event_date_revision: 1, public_token: "t" },
  registration_form: null, saved_details: { readiness: "unavailable" },
  admission_requirements: { ticket_selection_required: false, ticket_types: [], currency: "inr", host_waiver: null, invite_code_allowed: false, promo_codes_enabled: false, contact_requirements: { email: { fallback_required: false }, phone: { fallback_required: false } } },
  routes: { member_base: "/member", ordinary_register: { name: "register", url: "/api/v1/public/lab/events/t/register/" } },
} as unknown as ProgrammeContext;

it("sends the registered member to the ticket history that exists on this frontend", async () => {
  memberRequest.mockResolvedValue({ status: "registered" });
  render(<QueryClientProvider client={new QueryClient()}><OrdinaryProgrammeRegistration context={context} accountId={4} /></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "Register" }));
  expect(await screen.findByRole("link", { name: "Tickets and certificates" })).toHaveAttribute("href", "/member/events/history");
});

it("offers the payment step after registering for a priced ticket", async () => {
  memberRequest.mockResolvedValue({ status: "registered" });
  const priced = { ...context, admission_requirements: { ...context.admission_requirements,
    ticket_selection_required: true, ticket_types: [{ id: 8, name: "Workshop seat", amount: "25.00", spots_left: null }],
  } };
  render(<QueryClientProvider client={new QueryClient()}><OrdinaryProgrammeRegistration context={priced} accountId={4} /></QueryClientProvider>);
  fireEvent.change(screen.getByLabelText("Ticket"), { target: { value: "8" } });
  fireEvent.click(screen.getByRole("button", { name: "Register" }));
  expect(await screen.findByRole("link", { name: "Payments" })).toHaveAttribute("href", "/member/payments");
});

it("announces the registration in the status node mounted before Register (line-web-02-r6 F1)", async () => {
  memberRequest.mockResolvedValue({ status: "registered" });
  render(<QueryClientProvider client={new QueryClient()}><OrdinaryProgrammeRegistration context={context} accountId={4} /></QueryClientProvider>);
  const before = screen.getAllByRole("status");
  fireEvent.click(screen.getByRole("button", { name: "Register" }));
  const received = await screen.findByText(/^Registration received: /);
  expect(received).toHaveAttribute("role", "status");
  expect(before).toContain(received);
});
