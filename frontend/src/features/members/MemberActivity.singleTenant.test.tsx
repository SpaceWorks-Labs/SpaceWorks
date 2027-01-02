import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";

// UIUX-AUDIT-1.0.0 (UX-A): a single-tenant frontend has no /m/:slug/events route, so every link the
// member area builds must go through the tenant path helper, never a hard-coded /m/<slug>/ prefix.
vi.mock("../../lib/tenant", async () => {
  const actual = await vi.importActual<typeof import("../../lib/tenant")>("../../lib/tenant");
  return { ...actual, useTenant: () => ({ mode: "single", slug: "lab", loading: false }),
    useTenantPath: (slug: string) => (subpath = "") => actual.tenantPath("single", slug, subpath) };
});
vi.mock("../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), memberRequest: vi.fn(() => Promise.resolve([])), staffRequest: vi.fn(), staffRequestBlob: vi.fn() }));
vi.mock("./MemberCalendarActions", () => ({ MemberCalendarActions: () => null }));

import { MemberActivityPanel, type MemberActivity } from "./MemberActivity";

const activity: MemberActivity = {
  active_hardware_loans: [], machine_service_requests: [], bookings: { upcoming: [], past: [] }, event_registrations: [],
  recent_presence_sessions: [], currently_checked_in: false,
  accountability: { membership_active: true, waiver_acceptance_required: false, restriction_code: null },
};

it("links the empty events list to the single-tenant events page", () => {
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter>
    <MemberActivityPanel section="events" modules={["membership", "events"]} activity={activity} makerspaceId={7} makerspaceSlug="lab" makerspaceName="Lab" />
  </MemoryRouter></QueryClientProvider>);
  expect(screen.getByRole("link", { name: "See events" })).toHaveAttribute("href", "/events");
});
