import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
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

it.each(["events", "machines", "membership", "bookings", "inventory"])("keeps disabled presence and partner events hidden in a %s-only setup", async (family) => {
  setup(family === "inventory" ? ["request_workflow"] : [family]); show();
  // Wait for the real member branch, so absence assertions cannot pass while
  // session restoration still hides every panel.
  expect(await screen.findByRole("heading", { name: "Membership" })).toBeVisible();
  expect(screen.queryByRole("heading", { name: "Presence" })).toBeNull();
  expect(screen.queryByText("Partner events")).toBeNull();
  expect(vi.mocked(memberRequest).mock.calls.some(([path]) => path.includes("presence-sessions"))).toBe(false);
});

it("a stale events deep link never mounts PartnerEvents with events off", async () => {
  setup(["membership"]); show("events");
  expect(await screen.findByRole("heading", { name: "Membership" })).toBeVisible();
  expect(screen.queryByText("Partner events")).toBeNull();
});

it("mounts partner events when both the module and active member identity are present", async () => {
  setup(["membership", "events"]); show("events?section=partners");
  expect(await screen.findByText("Partner events")).toBeVisible();
});

it("bookings-only accounts can reach their own booking history", async () => {
  setup(["bookings"], false); show("bookings");
  expect(await screen.findByText("My booking history")).toBeVisible();
  expect(screen.queryByText("An active membership is required to view your activity.")).toBeNull();
  expect(vi.mocked(memberRequest).mock.calls.some(([path]) => path.endsWith("/activity"))).toBe(false);
});

it("renders presence only with the module and active membership", async () => {
  setup(["membership", "presence"]); show();
  expect(await screen.findByRole("heading", { name: "Presence" })).toBeVisible();
  await waitFor(() => expect(memberRequest).toHaveBeenCalledWith("/public/lab/presence-sessions/current"));
});


it("offers all enabled own histories to an account without membership while keeping the activity endpoint gated", async () => {
  setup(["request_workflow", "events", "bookings", "shop"], false, "active", ["loans.enabled"]);
  show();
  expect(await screen.findByRole("navigation", { name: "Your activity history" })).toBeVisible();
  for (const name of ["Borrowing history", "Event history", "Booking history", "Shop orders", "Payments & receipts"])
    expect(screen.getByRole("link", { name })).toBeVisible();
  expect(vi.mocked(memberRequest).mock.calls.some(([path]) => path.endsWith("/activity"))).toBe(false);
});

it.each([
  ["events", "Events", "Event history"],
  ["bookings", "Bookings", "Booking history"],
  ["notifications", "Inbox", undefined],
  ["membership", "Loans", undefined],
  ["shop", undefined, "Shop orders"],
  ["machine_service", undefined, "Machine jobs"],
  ["loans.enabled", "Loans", "Borrowing history"],
])("%s off removes its portal and history links", async (gate, tab, history) => {
  const modules = ["membership", "member_accounts", "bookings", "events", "notifications", "shop", "machine_service", "request_workflow"];
  const features = ["loans.enabled"];
  const contains = (list: string[]) => list.filter(key => key !== gate);
  setup(contains(modules), true, "active", contains(features));
  const off = show();
  const offHistory = within(await screen.findByRole("navigation", { name: "Your activity history" }));
  const offPortal = within(screen.getByRole("navigation", { name: "Member portal" }));
  if (tab) expect(offPortal.queryAllByRole("link", { name: tab })).toHaveLength(0);
  if (history) expect(offHistory.queryAllByRole("link", { name: history })).toHaveLength(0);
  expect(offPortal.getByRole("link", { name: "Payments" })).toBeVisible();
  if (gate === "membership") {
    expect(screen.queryAllByRole("heading", { name: "Member activity" })).toHaveLength(0);
    expect(vi.mocked(memberRequest).mock.calls.some(([path]) => path.endsWith("/activity"))).toBe(false);
  }
  off.unmount();

  setup(modules, true, "active", features);
  show();
  const onHistory = within(await screen.findByRole("navigation", { name: "Your activity history" }));
  const onPortal = within(screen.getByRole("navigation", { name: "Member portal" }));
  if (tab) expect(onPortal.getByRole("link", { name: tab })).toBeVisible();
  if (history) expect(onHistory.getByRole("link", { name: history })).toBeVisible();
  if (gate === "membership") expect(await screen.findByRole("heading", { name: "Member activity" })).toBeVisible();
});

it("hides the account link with the membership module off, and needs no other module (decision 2126)", async () => {
  const features = ["membership.self_service"];
  setup(["member_accounts"], true, "active", features);
  const off = show("account");
  await screen.findByRole("navigation", { name: "Personal account tools" });
  expect(screen.queryAllByRole("link", { name: "Manage your account" })).toHaveLength(0);
  off.unmount();

  setup(["membership"], true, "active", []);
  show("account");
  expect(await screen.findByRole("link", { name: "Manage your account" })).toBeVisible();
});

it("hides member incident reporting with safety.incidents off", async () => {
  setup(["membership", "member_accounts"]);
  const off = show();
  await screen.findByRole("navigation", { name: "Your activity history" });
  expect(screen.queryAllByRole("heading", { name: "Incident reports" })).toHaveLength(0);
  off.unmount();

  setup(["membership", "member_accounts"], true, "active", ["safety.incidents"]);
  show();
  expect(await screen.findByRole("heading", { name: "Incident reports" })).toBeVisible();
});
