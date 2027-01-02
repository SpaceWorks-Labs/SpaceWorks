/** space-clock-r3 F3: the member's page hands the space's zone to the community area, so a day pass reads as the
 *  space's day there too. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { bootstrapTenant, memberRequest } from "../../lib/api";
import { MemberArea } from "./MemberArea";

vi.mock("../../lib/api", async (original) => ({ ...await original<typeof import("../../lib/api")>(),
  bootstrapTenant: vi.fn(), memberRequest: vi.fn(), refreshAccessToken: vi.fn().mockResolvedValue(false), getAccessToken: vi.fn().mockReturnValue(""),
}));
vi.mock("./PartnerEvents", () => ({ PartnerEvents: () => <h2>Partner events</h2> }));
vi.mock("./MemberActivity", () => ({ MemberActivityPanel: () => <h2>Member activity</h2> }));
vi.mock("./MemberCardPanel", () => ({ MemberCardPanel: () => null }));
vi.mock("./MemberDirectory", () => ({ MemberDirectory: () => null }));
vi.mock("./MemberProfilePanel", () => ({ MemberProfilePanel: () => null }));
vi.mock("../bookings/MyBookings", () => ({ MyBookings: () => <h2>My booking history</h2> }));
vi.mock("../incidents/MemberIncidentReports", () => ({ MemberIncidentReports: () => <h2>Incident reports</h2> }));
vi.mock("../community/member/MemberCommunityArea", () => ({
  MemberCommunityArea: ({ timeZone }: { timeZone?: string }) => <p>{`community zone ${timeZone ?? "none"}`}</p> }));

function setup(modules: string[], member = true, status = "active", features: string[] = []) {
  vi.mocked(bootstrapTenant).mockResolvedValue({ makerspace: { id: 7, slug: "lab", name: "Lab", public_code: "LAB1", location: "", membership_policy: "request", geofence_enabled: false }, modules, features, workflows: [], frontend: { type: "makerspace", hostname: "", allowed_origins: [] }, theme: {}, branding: {}, email_enabled: false, public_api: { base_url: "", publishable_key: "", inventory_path: "" } } as Awaited<ReturnType<typeof bootstrapTenant>>);
  vi.mocked(memberRequest).mockImplementation(async (path) => {
    if (path === "/memberships/me") return { memberships: member ? [{ makerspace: { slug: "lab", name: "Lab" }, membership_status: status, role: "Member" }] : [], requests: [] };
    if (path === "/memberships/invitations") return { invitations: [] };
    if (path === "/member/archived-payments") return [];
    if (path.endsWith("/payments?page=1")) return { count: 0, next: null, previous: null, results: [] };
    if (path.endsWith("/waiver")) return { has_waiver: false };
    if (path.endsWith("/current")) return { active: false };
    if (path.endsWith("/activity")) return { notices: [], active_hardware_loans: [], event_registrations: [] };
    if (path === "/auth/me") return { email_verified: true };
    return {};
  });
}
function show(tab = "overview") {
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={[`/m/lab/member/${tab}`]}><Routes><Route path="/m/:slug/member/:memberTab" element={<MemberArea />} /></Routes></MemoryRouter>
  </QueryClientProvider>);
}
beforeEach(() => vi.clearAllMocks());

it("passes the space's zone to the community area", async () => {
  setup(["membership"]);
  const boot = await vi.mocked(bootstrapTenant)({ slug: "lab" });
  vi.mocked(bootstrapTenant).mockResolvedValue({ ...boot, makerspace: { ...boot.makerspace, timezone: "Pacific/Chatham" } });
  show();
  expect(await screen.findByText("community zone Pacific/Chatham")).toBeVisible();
});
