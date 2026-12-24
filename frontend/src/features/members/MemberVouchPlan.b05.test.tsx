import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { bootstrapTenant, memberRequest, tenantPublicRequest } from "../../lib/api";
import { TenantProvider } from "../../lib/tenant";
import { MemberArea } from "./MemberArea";

vi.mock("../../lib/api", async (original) => ({ ...await original<typeof import("../../lib/api")>(), bootstrapTenant: vi.fn(), memberRequest: vi.fn(), tenantPublicRequest: vi.fn(), refreshAccessToken: vi.fn().mockResolvedValue(false), getAccessToken: vi.fn().mockReturnValue("") }));

describe("vouching offered by a plan (backend-B05-r3 F2)", () => {
  it("shows the vouch form when the space joins by approval and a plan joins by vouches", async () => {
    vi.mocked(bootstrapTenant).mockResolvedValue({ makerspace: { id: 7, slug: "workshop", name: "Workshop", membership_policy: "request" }, modules: ["membership"] } as Awaited<ReturnType<typeof bootstrapTenant>>);
    vi.mocked(tenantPublicRequest).mockResolvedValue({ join_mode: "approval", vouching: true, vouches_required: 1, payment_timing: "after_activation", application_schema: null, joining_fee: "0.00", default_plan: null });
    vi.mocked(memberRequest).mockImplementation((path) => Promise.resolve(path === "/memberships/me" ? { memberships: [{ makerspace: { id: 7, slug: "workshop", name: "Workshop" }, membership_status: "active", role: "Member" }], requests: [] } : path === "/memberships/invitations" ? { invitations: [] } : path === "/auth/me" ? { email_verified: true }
      : path.endsWith("/activity") ? { active_hardware_loans: [], recent_presence_sessions: [], currently_checked_in: false, accountability: { waiver_acceptance_required: false }, bookings: { upcoming: [], past: [] }, event_registrations: [], notices: [] } : []) as ReturnType<typeof memberRequest>);
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={["/m/workshop/member"]}><TenantProvider><Routes><Route path="/m/:slug/member/*" element={<MemberArea />} /></Routes></TenantProvider></MemoryRouter></QueryClientProvider>);
    expect(await screen.findByRole("button", { name: "Record my vouch" })).toBeVisible();
  });
});
