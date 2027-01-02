import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, within, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { MemberArea } from "./MemberArea";
import { TenantProvider } from "../../lib/tenant";
import { bootstrapTenant, memberRequest } from "../../lib/api";
import { expectNoA11yViolations } from "../../test/axe";

vi.mock("../../lib/api", async (original) => ({ ...await original<typeof import("../../lib/api")>(),
  bootstrapTenant: vi.fn(), memberRequest: vi.fn(), refreshAccessToken: vi.fn().mockResolvedValue(false), getAccessToken: vi.fn().mockReturnValue(""),
}));
vi.mock("./MemberProfilePanel", () => ({ MemberProfilePanel: () => <h2>Profile controls</h2> }));
vi.mock("./MemberCardPanel", () => ({ MemberCardPanel: () => null }));
vi.mock("./MemberDirectory", () => ({ MemberDirectory: () => null }));
vi.mock("./PartnerEvents", () => ({ PartnerEvents: () => null }));
vi.mock("../bookings/MyBookings", () => ({ MyBookings: ({ slug }: { slug: string }) => <h2>Booking controls for {slug}</h2> }));
vi.mock("../machine-access/MemberMachineAccess", () => ({ MemberMachineAccess: () => <h2>My machine access page</h2> }));
vi.mock("../notifications/MemberNotifications", () => ({ MemberNotifications: ({ features }: { features: string[] }) => <>
  {features.includes("notifications.member_inbox") ? <h2>Personal inbox</h2> : null}
  {features.includes("notifications.member_preferences") ? <h2>Notification preferences</h2> : null}
</> }));
const modules = ["membership", "request_workflow", "bookings", "events"];
const activity = {
  active_hardware_loans: [{ label: "Drill loan", checked_out_at: "2026-10-01", due_at: "2026-10-12", overdue: false }],
  recent_presence_sessions: [], currently_checked_in: false, accountability: { waiver_acceptance_required: false },
  bookings: { upcoming: [{ space_name: "My bench", starts_at: "2026-11-01", ends_at: "2026-11-02", status: "confirmed" }], past: [] },
  // The Events tab opens on "Going", which holds only events that have not ended, so keep this one in the future.
  event_registrations: [{ registration_id: 1, event_title: "My workshop", starts_at: "2099-11-01", status: "cancelled", checkin_token: null }],
  notices: [{ event: "loan", title: "Return your drill", body: "Due soon", level: "warning" }],
};
function setup(enabled = modules, hasMembership = true, features: string[] = [], status = "active") {
  vi.mocked(bootstrapTenant).mockResolvedValue({ makerspace: { id: 7, slug: "lab", name: "Lab", membership_policy: "invite_only" }, modules: enabled, features } as Awaited<ReturnType<typeof bootstrapTenant>>);
  vi.mocked(memberRequest).mockImplementation(async (path) => {
    if (path === "/memberships/me") return { memberships: hasMembership ? [{ makerspace: { slug: "lab", name: "Lab" }, membership_status: status, role: "Member", can_refer: true, referrals_enabled: true }] : [], requests: [] };
    if (path === "/memberships/invitations") return { invitations: [] };
    if (path.endsWith("/waiver")) return { has_waiver: false };
    if (path.endsWith("/current")) return { active: false };
    if (path.endsWith("/activity")) return activity;
    if (path === "/member/archived-payments") return [];
    if (path.endsWith("/payments?page=1")) return { count: 1, next: null, previous: null, results: [{ id: 5, amount: "10.00", currency: "usd", status: "pending", subject_label: "Loan deposit", online_payment_available: false }] };
    if (path === "/auth/me") return { email_verified: true };
    return {};
  });
}
function show(tab: string, base = "/m/lab/member") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return { client, ...render(<QueryClientProvider client={client}>
    <MemoryRouter initialEntries={[`${base}/${tab}`]}><TenantProvider><Routes><Route path="/m/:slug/member/account" element={<h1>Self-service page</h1>} /><Route path="/member/account" element={<h1>Self-service page</h1>} /><Route path="/m/:slug/member/:memberTab" element={<MemberArea />} /><Route path="/member/:memberTab" element={<MemberArea />} /></Routes></TenantProvider></MemoryRouter>
  </QueryClientProvider>) };
}
beforeEach(() => { vi.clearAllMocks(); });

it.each(["account_restricted", "account_suspended"])("opens the limited account screen for %s even from Home", async code => {
  setup([], false);
  const { StructuredApiError } = await import("../../lib/api");
  const previous = vi.mocked(memberRequest).getMockImplementation()!;
  vi.mocked(memberRequest).mockImplementation((path, options) => path === "/memberships/me"
    ? Promise.reject(new StructuredApiError(401, { detail: "Limited account", code })) : previous(path, options));
  const view = show("overview");
  expect(await screen.findByText(code === "account_restricted"
    ? "Your account is restricted at this space. You can pay outstanding charges or contact the front desk for help."
    : "Your account is suspended at this space. Contact the front desk for help restoring access.")).toBeVisible();
  expect(await screen.findByText("Loan deposit")).toBeVisible();
  expect(screen.getByRole("button", { name: "Sign out" })).toBeVisible();
  expect(screen.queryByRole("button", { name: "Sign in to your account" })).toBeNull();
  expect(screen.queryByRole("navigation", { name: "Member portal" })).toBeNull();
  const loans = screen.queryByRole("link", { name: "View current loans" });
  if (code === "account_restricted") expect(loans).toHaveAttribute("href", "/m/lab/member/loans/history");
  else expect(loans).toBeNull();
  expect(screen.queryByText("Profile controls")).toBeNull();
  await expectNoA11yViolations(view.container);
});

it.each([["loans", "Drill loan"], ["bookings", "Booking controls for lab"], ["events", "My workshop"]])("reuses only the selected %s activity section", async (tab, content) => {
  // A space that lends sends `loans.enabled`; the Loans tab follows it (role-screen audit 1.0.0).
  setup(modules, true, ["loans.enabled"]); show(tab);
  expect(await screen.findByText(new RegExp(content))).toBeVisible();
  for (const other of ["Drill loan", "My bench", "My workshop"].filter((label) => label !== content)) expect(screen.queryByText(new RegExp(other))).toBeNull();
  expect(screen.queryByText("Profile controls")).toBeNull();
});

it("keeps borrower debts available with no membership or payment rail module", async () => {
  setup([], false); show("payments");
  expect(await screen.findByText("Loan deposit")).toBeVisible();
  expect(screen.getByText("Pay at the space")).toBeVisible();
  expect(screen.getByRole("button", { name: "Show documents" })).toBeVisible();
  expect(within(screen.getByRole("navigation", { name: "Member portal" })).queryByRole("link", { name: "Loans" })).toBeNull();
  expect(memberRequest).not.toHaveBeenCalledWith("/member/makerspaces/7/activity");
});

it("shows personal derived notices in Inbox and moves profiles to Account", async () => {
  setup(); const view = show("inbox");
  expect(await screen.findByText("Return your drill")).toBeVisible();
  expect(screen.queryByText("Drill loan")).toBeNull();
  expect(vi.mocked(memberRequest).mock.calls.some(([path]) => path.includes("notifications"))).toBe(false);
  fireEvent.click(within(screen.getByRole("navigation", { name: "Member portal" })).getByRole("link", { name: "Account" }));
  expect(await screen.findByText("Profile controls")).toBeVisible();
  expect(screen.queryByText("Return your drill")).toBeNull();
  await expectNoA11yViolations(view.container);
});

it("offers sign-in from an account-only Payments deep link", async () => {
  setup([], false);
  const { StructuredApiError } = await import("../../lib/api");
  const previous = vi.mocked(memberRequest).getMockImplementation()!;
  vi.mocked(memberRequest).mockImplementation((path, options) => path === "/memberships/me" ? Promise.reject(new StructuredApiError(401, { detail: "Sign in" })) : previous(path, options));
  show("payments");
  expect(await screen.findByRole("button", { name: "Sign in to your account" })).toBeVisible();
  await waitFor(() => expect(memberRequest).toHaveBeenCalledWith("/member/makerspaces/7/payments?page=1", expect.objectContaining({ signal: expect.anything() })));
});

it("hides cached member notices immediately when the membership module is turned off", async () => {
  setup(); const view = show("inbox");
  expect(await screen.findByText("Return your drill")).toBeVisible();
  act(() => view.client.setQueryData(["member", "lab", "bootstrap"], {
    makerspace: { id: 7, slug: "lab", name: "Lab", membership_policy: "invite_only" }, modules: [],
  }));
  await waitFor(() => expect(within(screen.getByRole("navigation", { name: "Member portal" })).queryByRole("link", { name: "Inbox" })).toBeNull());
  expect(screen.queryByText("Return your drill")).toBeNull();
  expect(view.client.getQueryData(["member", "lab", "activity"])).toEqual(activity);
});

it("hides cached activity when refreshed membership authorization is refused", async () => {
  setup(); const view = show("inbox");
  expect(await screen.findByText("Return your drill")).toBeVisible();
  const { StructuredApiError } = await import("../../lib/api");
  const previous = vi.mocked(memberRequest).getMockImplementation()!;
  vi.mocked(memberRequest).mockImplementation((path, options) => path === "/memberships/me"
    ? Promise.reject(new StructuredApiError(401, { detail: "Sign in" })) : previous(path, options));
  await act(async () => { await view.client.invalidateQueries({ queryKey: ["member", "memberships"] }); });
  await waitFor(() => expect(screen.queryByText("Return your drill")).toBeNull());
  expect(screen.getByRole("button", { name: "Sign in to your account" })).toBeVisible();
  expect(view.client.getQueryData(["member", "lab", "activity"])).toEqual(activity);
  // Signed out, the portal offers Home only (role-screen audit 1.0.0): no Payments tab to reopen the debt list.
  expect(within(screen.getByRole("navigation", { name: "Member portal" })).queryByRole("link", { name: "Payments" })).toBeNull();
  expect(screen.queryByText("Loan deposit")).toBeNull();
});

it.each(["membership.self_service", "membership.self_export"])("keeps %s and other account controls reachable through the Account tab", async (feature) => {
  setup([...modules, "machines", "member_accounts"], true, [feature]); show("overview");
  expect(await within(await screen.findByRole("navigation", { name: "Member portal" })).findByRole("link", { name: "Account" })).toHaveAttribute("href", "/m/lab/member/account-portal");
  expect(screen.queryByText("My machine access page")).toBeNull();
  fireEvent.click(within(screen.getByRole("navigation", { name: "Member portal" })).getByRole("link", { name: "Account" }));
  fireEvent.click(await screen.findByRole("link", { name: "My machine access" }));
  expect(await screen.findByText("My machine access page")).toBeVisible();
  fireEvent.click(screen.getByRole("link", { name: "Invite a friend" }));
  expect(await screen.findByRole("heading", { name: "Refer someone" })).toBeVisible();
  const link = screen.getByRole("link", { name: "Manage your account" });
  expect(link).toHaveAttribute("href", "/m/lab/member/account");
  fireEvent.click(link);
  expect(await screen.findByRole("heading", { name: "Self-service page" })).toBeVisible();
});

it("uses the unscoped self-service URL on a single-space portal", async () => {
  setup(["membership", "member_accounts"], true, ["membership.self_service"]); show("account-portal", "/member");
  expect(await screen.findByRole("link", { name: "Manage your account" })).toHaveAttribute("href", "/member/account");
});

it.each([
  [[], ["membership.self_service"], "active"],
  [["membership", "member_accounts"], ["membership.self_service"], "revoked"],
] as const)("hides the account link when the membership module is off or the membership has ended (%j)", async (enabled, features, status) => {
  setup([...enabled], true, [...features], status); show("account-portal");
  await screen.findByRole("link", { name: "Manage two-step sign-in" });
  expect(screen.queryByRole("link", { name: "Manage your account" })).toBeNull();
});

// persona-fx-membership-r2 F2: "Cancel renewal" is behind these links, and cancelling needs no self-service (2126).
it.each([[["membership"]], [["membership", "member_accounts"]]])("shows an active member the way to Cancel renewal with every self-service switch off (%j)", async (enabled) => {
  setup([...enabled], true, []);
  const account = show("account-portal");
  expect(await screen.findByRole("link", { name: "Manage your account" })).toHaveAttribute("href", "/m/lab/member/account");
  expect(screen.getByRole("link", { name: /Account & security/ })).toHaveAttribute("href", "/m/lab/member/account");
  account.unmount();
  show("overview");
  expect(await screen.findByRole("link", { name: "Membership, plan and pauses" })).toHaveAttribute("href", "/m/lab/member/account?section=membership");
});

it("shows a former member neither link", async () => {
  setup(["membership", "member_accounts"], true, ["membership.self_service"], "revoked");
  const home = show("overview");
  await screen.findByRole("navigation", { name: "Your activity history" });
  expect(screen.queryByRole("link", { name: "Membership, plan and pauses" })).toBeNull();
  home.unmount();
  show("account-portal");
  await screen.findByRole("link", { name: "Manage two-step sign-in" });
  expect(screen.queryByRole("link", { name: /Manage your account|Account & security/ })).toBeNull();
});

it("hides cached account controls when their modules turn off", async () => {
  setup([...modules, "machines", "member_accounts"], true, ["membership.self_service"]);
  const view = show("account-portal");
  fireEvent.click(await screen.findByRole("link", { name: "My machine access" }));
  expect(await screen.findByText("My machine access page")).toBeVisible();
  fireEvent.click(screen.getByRole("link", { name: "Invite a friend" }));
  expect(await screen.findByRole("heading", { name: "Refer someone" })).toBeVisible();
  act(() => view.client.setQueryData(["member", "lab", "bootstrap"], {
    makerspace: { id: 7, slug: "lab", name: "Lab", membership_policy: "invite_only" }, modules: [], features: ["membership.self_service"],
  }));
  await waitFor(() => expect(screen.queryByText("My machine access page")).toBeNull());
  expect(screen.queryByText("Profile controls")).toBeNull();
  expect(screen.queryByRole("heading", { name: "Refer someone" })).toBeNull();
  expect(screen.queryByRole("link", { name: "Manage your account" })).toBeNull();
});

it("places the personal inbox and preferences only in Inbox and respects the notifications module", async () => {
  setup([...modules, "notifications"], true, ["notifications.member_inbox", "notifications.member_preferences"]);
  const view = show("overview");
  expect(await screen.findByText("Return your drill")).toBeVisible();
  expect(screen.queryByText("Personal inbox")).toBeNull();
  fireEvent.click(within(screen.getByRole("navigation", { name: "Member portal" })).getByRole("link", { name: "Inbox" }));
  expect(await screen.findByText("Personal inbox")).toBeVisible();
  expect(screen.getByText("Notification preferences")).toBeVisible();
  act(() => view.client.setQueryData(["member", "lab", "bootstrap"], {
    makerspace: { id: 7, slug: "lab", name: "Lab", membership_policy: "invite_only" }, modules, features: ["notifications.member_inbox", "notifications.member_preferences"],
  }));
  await waitFor(() => expect(screen.queryByText("Personal inbox")).toBeNull());
  expect(screen.queryByText("Notification preferences")).toBeNull();
  expect(screen.getByText("Return your drill")).toBeVisible();
});

it("places booking management only in Bookings and removes it when bookings turn off", async () => {
  setup(); const view = show("overview");
  expect(await screen.findByText("Return your drill")).toBeVisible();
  expect(screen.queryByText("Booking controls for lab")).toBeNull();
  fireEvent.click(within(screen.getByRole("navigation", { name: "Member portal" })).getByRole("link", { name: "Bookings" }));
  expect(await screen.findByText("Booking controls for lab")).toBeVisible();
  act(() => view.client.setQueryData(["member", "lab", "bootstrap"], {
    makerspace: { id: 7, slug: "lab", name: "Lab", membership_policy: "invite_only" }, modules: ["membership"], features: [],
  }));
  await waitFor(() => expect(screen.queryByText("Booking controls for lab")).toBeNull());
  expect(screen.queryByText(/My bench/)).toBeNull();
});


it("keeps membership-only account sections absent for an account-only borrower", async () => {
  setup([], false); show("account-portal?section=card");
  expect(await screen.findByRole("link", { name: "Invitations" })).toHaveAttribute("aria-current", "page");
  for (const name of ["Profile", "Card", "My machine access", "Community", "Invite a friend"]) expect(screen.queryByRole("link", { name })).toBeNull();
  expect(screen.queryByText("Profile controls")).toBeNull();
  expect(screen.queryByRole("link", { name: "Manage your account" })).toBeNull();
});

it("falls back an unknown account section to the first allowed section", async () => {
  setup(); show("account-portal?section=unknown");
  expect(await screen.findByText("Profile controls")).toBeVisible();
  expect(screen.getByRole("link", { name: "Profile" })).toHaveAttribute("aria-current", "page");
});

it.each([["suspended", /access to Lab is paused/], ["revoked", /Join Lab/]])("matches the overview header to a %s membership", async (status, copy) => {
  setup(["membership"], true, [], status); show("overview");
  expect(await screen.findByText(copy)).toBeVisible();
  if (status !== "revoked") expect(screen.queryByText(/Join Lab/)).toBeNull();
});

it("says a pending request is awaiting review instead of inviting a join", async () => {
  setup(["membership"], false); show("overview");
  const previous = vi.mocked(memberRequest).getMockImplementation()!;
  vi.mocked(memberRequest).mockImplementation(async (path, options) => path === "/memberships/me"
    ? { memberships: [], requests: [{ id: 3, makerspace: { slug: "lab", name: "Lab" }, state: "requested", kind: "request" }] } : previous(path, options));
  expect(await screen.findByText(/request to join Lab is awaiting review/)).toBeVisible();
  expect(screen.queryByText(/Join Lab and make/)).toBeNull();
});

it("keeps sign-in and the invitation-code claim reachable when the makerspace fails to load", async () => {
  const { StructuredApiError } = await import("../../lib/api");
  setup();
  vi.mocked(bootstrapTenant).mockRejectedValue(new Error("down"));
  const previous = vi.mocked(memberRequest).getMockImplementation()!;
  // A 404 on archived payments (rail removed) leaves nothing else to show, so the layout swaps to its error block.
  vi.mocked(memberRequest).mockImplementation((path, options) => path === "/memberships/me" ? Promise.reject(new StructuredApiError(401, { detail: "Sign in" }))
    : path === "/member/archived-payments" ? Promise.reject(new StructuredApiError(404, { detail: "Gone" })) : previous(path, options));
  show("overview");
  expect(await screen.findByText("Couldn't load your makerspace. Try again.")).toBeVisible();
  expect(await screen.findByRole("button", { name: "Sign in to your account" })).toBeVisible();
});

it("keeps a visible theme toggle in the member shell", async () => {
  setup(); show("overview");
  expect(await screen.findByRole("button", { name: /Switch to (dark|light) mode/ })).toBeVisible();
});
