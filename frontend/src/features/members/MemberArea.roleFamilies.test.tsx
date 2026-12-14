import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import type { MemberActivity } from "../../generated/api";
import { bootstrapTenant, getAccessToken, memberRequest, refreshAccessToken } from "../../lib/api";
import { ACTION_FAMILIES, familyRole, type ActionFamily } from "../../test/rbacActionFamilies";
import { TenantProvider } from "../../lib/tenant";
import { MemberArea } from "./MemberArea";

// Decision 1094 (condition A), lane UX-A: a person holding a custom role granted ONLY one area family (derived
// from backend rbac_actions.py via test/rbacActionFamilies.ts, never hand-written) uses the member area exactly
// as a plain member does. The member portal never widens by staff authority: the tabs and Home sections depend
// on the space's modules and the person's membership, so no area leaks into another.
vi.mock("./memberCard/offlineCard", async (original) => ({ ...await original<typeof import("./memberCard/offlineCard")>(), forgetOfflineMemberData: vi.fn() }));
vi.mock("../../lib/api", async (original) => ({ ...await original<typeof import("../../lib/api")>(), bootstrapTenant: vi.fn(), getAccessToken: vi.fn(), memberRequest: vi.fn(), refreshAccessToken: vi.fn(), setAccessToken: vi.fn() }));
vi.mock("./MemberActivity", () => ({ MemberActivityPanel: () => null }));
vi.mock("./PartnerEvents", () => ({ PartnerEvents: () => null }));
vi.mock("./MemberCardPanel", () => ({ MemberCardPanel: () => null }));

const MODULES = ["member_accounts", "membership", "request_workflow", "events", "bookings", "shop", "payments"];
const activity: MemberActivity = {
  active_hardware_loans: [],
  recent_presence_sessions: [],
  currently_checked_in: false,
  accountability: { membership_active: true, waiver_acceptance_required: false, restriction_code: null },
};

async function portalTabsFor(role: string, actions: readonly string[]) {
  vi.mocked(getAccessToken).mockReturnValue("");
  vi.mocked(refreshAccessToken).mockResolvedValue(false);
  vi.mocked(bootstrapTenant).mockResolvedValue({ makerspace: { id: 3, slug: "workshop", name: "Workshop", membership_policy: "request", geofence_enabled: false }, modules: MODULES, features: ["loans.enabled"] } as Awaited<ReturnType<typeof bootstrapTenant>>);
  vi.mocked(memberRequest).mockImplementation((path) => Promise.resolve(
    path === "/memberships/me" ? { memberships: [{ makerspace: { id: 3, slug: "workshop", name: "Workshop" }, membership_status: "active", role, actions, waiver_acceptance_required: false, can_verify: false, can_refer: false, referrals_enabled: false }], requests: [] }
      : path === "/memberships/invitations" ? { invitations: [] }
      : path === "/member/makerspaces/3/activity" ? activity
      : path === "/auth/me" ? { email_verified: true, actions } : [],
  ) as ReturnType<typeof memberRequest>);
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={["/m/workshop/member"]}><TenantProvider><Routes><Route path="/m/:slug/member/*" element={<MemberArea />} /></Routes></TenantProvider></MemoryRouter></QueryClientProvider>);
  await screen.findByRole("heading", { name: "Membership" });
  const nav = screen.getByRole("navigation", { name: "Member portal" });
  const tabs = within(nav).getAllByRole("link").map((link) => `${link.textContent}|${link.getAttribute("href")}`);
  const staffLinks = screen.queryAllByRole("link").filter((link) => (link.getAttribute("href") ?? "").includes("/admin")).length;
  cleanup();
  return { tabs, staffLinks };
}

describe("member area for each single-family custom role (decision 1094)", () => {
  it("matches a plain member's portal for every family", async () => {
    const plain = await portalTabsFor("Member", []);
    expect(plain.tabs.length).toBeGreaterThan(0);
    for (const family of Object.keys(ACTION_FAMILIES) as ActionFamily[]) {
      const held = await portalTabsFor(`${family} desk`, familyRole(family));
      expect(held.tabs, `${family} role sees the member portal unchanged`).toEqual(plain.tabs);
      expect(held.staffLinks, `${family} role gets no staff link inside the member area`).toBe(plain.staffLinks);
    }
  }, 60_000);
});
