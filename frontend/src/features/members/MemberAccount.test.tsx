import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { TenantProvider } from "../../lib/tenant";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { Link, MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as offlineCard from "./memberCard/offlineCard";
import { memberRequest, bootstrapTenant, refreshAccessToken, logout } from "../../lib/api";
import { MemberAccountPage } from "./MemberAccountPage";
import { MemberAccountProfile } from "./MemberAccountProfile";
import { MemberAccountSessions } from "./MemberAccountSessions";
import { MemberAccountMembership } from "./MemberAccountMembership";
import { MemberAccountExports } from "./MemberAccountExports";
import { StructuredApiError } from "../../lib/api/errors";
import type { DeletionPreview } from "./accountDeletionApi";

vi.mock("../../lib/api", async () => ({ ...await vi.importActual("../../lib/api"), memberRequest: vi.fn(), bootstrapTenant: vi.fn(), refreshAccessToken: vi.fn(), clearAccessToken: vi.fn(), logout: vi.fn() }));
vi.mock("./MemberClaimSession", () => ({ hasClaimSession: () => false }));
vi.mock("./MemberAuthPanel", () => ({ MemberAuthPanel: ({ onAuthenticated }: { onAuthenticated: () => void }) => <button onClick={onAuthenticated}>Complete sign in</button> }));

function show(node: React.ReactNode, entry = "/", client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })) {
  return render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[entry]}><TenantProvider>{node}</TenantProvider></MemoryRouter></QueryClientProvider>);
}
const prefix = "/member/makerspaces/7/account";
const profile = { display_name: "Ada", first_name: "Ada", last_name: "L", phone: "123" };
const page = <T,>(results: T[]) => ({ count: results.length, next: null, previous: null, results });
const deletion: DeletionPreview = { deletable: true, restorable: true, restore_reason: "Within the archive window",
  blockers: [], reauth: { required: false, methods: [] } };

beforeEach(() => { vi.resetAllMocks(); vi.mocked(refreshAccessToken).mockResolvedValue(true); });

describe("Member account", () => {
  it("keeps core payment history linked from account tools without membership or a payment rail", async () => {
    vi.mocked(bootstrapTenant).mockResolvedValue({ makerspace: { id: 7 }, modules: [], features: [] } as never);
    vi.mocked(memberRequest).mockImplementation(async path => path === "/auth/account/deletion" ? deletion : page([]));
    show(<Routes><Route path="/m/:slug/member/account" element={<MemberAccountPage />} /></Routes>, "/m/lab/member/account");
    expect(await screen.findByRole("navigation", { name: "Your activity history" })).toBeVisible();
    expect(screen.getByRole("link", { name: "Payments & receipts" })).toHaveAttribute("href", "/m/lab/member/payments");
    expect(screen.queryByRole("link", { name: "Borrowing history" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Event history" })).toBeNull();
  });

  it("links enabled own event, booking, loan and Shop histories from account tools without membership", async () => {
    vi.mocked(bootstrapTenant).mockResolvedValue({ makerspace: { id: 7 }, modules: ["request_workflow", "events", "bookings", "shop"], features: ["loans.enabled"] } as never);
    vi.mocked(memberRequest).mockImplementation(async path => path === "/auth/account/deletion" ? deletion : page([]));
    show(<Routes><Route path="/m/:slug/member/account" element={<MemberAccountPage />} /></Routes>, "/m/lab/member/account");
    expect(await screen.findByRole("link", { name: "Borrowing history" })).toHaveAttribute("href", "/m/lab/member/loans/history");
    expect(screen.getByRole("link", { name: "Event history" })).toHaveAttribute("href", "/m/lab/member/events/history");
    expect(screen.getByRole("link", { name: "Booking history" })).toHaveAttribute("href", "/m/lab/member/bookings?period=past");
    expect(screen.getByRole("link", { name: "Shop orders" })).toHaveAttribute("href", "/m/lab/member/shop-orders");
  });

  it("edits member profile fields and refreshes the query", async () => {
    vi.mocked(memberRequest).mockResolvedValue(profile);
    show(<MemberAccountProfile makerspaceId={7} />);
    fireEvent.change(await screen.findByRole("textbox", { name: "Display name" }), { target: { value: "Ada Maker" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(memberRequest).toHaveBeenCalledWith(`${prefix}/profile`, { method: "PATCH", body: JSON.stringify({ ...profile, display_name: "Ada Maker" }) }));
    expect(await screen.findByText("Profile saved.")).toBeVisible();
    expect(screen.queryByRole("textbox", { name: "Email" })).toBeNull();
  });

  it("revokes the selected current session and reports sign-out", async () => {
    const signedOut = vi.fn();
    vi.mocked(memberRequest).mockResolvedValue(page([{ id: "web:abc", kind: "web", created_at: "2026-10-01T00:00:00Z", expires_at: null, last_used_at: null, current: true }]));
    show(<MemberAccountSessions makerspaceId={7} onSignedOut={signedOut} />);
    fireEvent.click(await screen.findByRole("button", { name: "Revoke this session…" }));
    expect(memberRequest).not.toHaveBeenCalledWith(`${prefix}/sessions/web%3Aabc`, { method: "DELETE" }); // UX-PRO M5
    fireEvent.click(await screen.findByRole("button", { name: "Sign out here" }));
    await waitFor(() => expect(memberRequest).toHaveBeenCalledWith(`${prefix}/sessions/web%3Aabc`, { method: "DELETE" }));
    await waitFor(() => expect(signedOut).toHaveBeenCalled());
  });

  it("requires a reason and confirmation before leaving", async () => {
    const left = vi.fn();
    vi.mocked(memberRequest).mockResolvedValue({ status: "active", renewal_cancelled_at: null });
    show(<MemberAccountMembership makerspaceId={7} onLeft={left} />);
    fireEvent.click(await screen.findByRole("button", { name: /Leave makerspace/ }));
    expect(screen.getByRole("button", { name: "Confirm leave" })).toBeDisabled();
    fireEvent.change(screen.getByRole("textbox", { name: "Reason" }), { target: { value: "Moving" } });
    fireEvent.click(screen.getByRole("button", { name: "Confirm leave" }));
    await waitFor(() => expect(memberRequest).toHaveBeenCalledWith(`${prefix}/leave`, { method: "POST", body: JSON.stringify({ reason: "Moving" }) }));
    await waitFor(() => expect(left).toHaveBeenCalled());
  });

  it("requests an export and shows a short-lived download link", async () => {
    vi.mocked(memberRequest).mockImplementation(async (path, options) => {
      if (path.endsWith("/download")) return { url: "https://files.example.test/signed", expires_at: "2030-01-01T00:05:00Z" };
      if (options?.method === "POST") return { id: "job", status: "available" };
      return page([{ id: "job", status: "available", created_at: "2026-10-01T00:00:00Z", expires_at: "2030-01-01T00:00:00Z" }]);
    });
    show(<MemberAccountExports makerspaceId={7} />);
    fireEvent.click(screen.getByRole("button", { name: "Request data export" }));
    await waitFor(() => expect(memberRequest).toHaveBeenCalledWith(`${prefix}/exports`, { method: "POST" }));
    fireEvent.click(await screen.findByRole("button", { name: "Prepare download link" }));
    expect(await screen.findByRole("link", { name: "Download ZIP" })).toHaveAttribute("href", "https://files.example.test/signed");
  });

  it("keeps account deletion available without tenant self-service or membership", async () => {
    vi.mocked(bootstrapTenant).mockResolvedValue({ makerspace: { id: 7 }, modules: ["member_accounts"], features: [] } as never);
    vi.mocked(memberRequest).mockImplementation(async (path) => path === "/auth/account/deletion" ? deletion : page([]));
    show(<Routes><Route path="*" element={<MemberAccountPage />} /></Routes>);
    expect(await screen.findByRole("heading", { name: "Delete account", level: 3 })).toBeVisible();
    await waitFor(() => expect(memberRequest).toHaveBeenCalledWith("/auth/account/deletion"));
    expect(vi.mocked(memberRequest).mock.calls.some(([path]) => path.startsWith(prefix))).toBe(false);
    expect(screen.queryByRole("textbox", { name: "Display name" })).toBeNull();
  });

  it("honors a Security link without tenant self-service or membership", async () => {
    vi.mocked(bootstrapTenant).mockResolvedValue({ makerspace: { id: 7 }, modules: ["member_accounts"], features: [] } as never);
    show(<MemberAccountPage />, "/?section=security");
    expect(await screen.findByRole("button", { name: "Sign out everywhere" })).toBeVisible();
    expect(screen.getByRole("link", { name: "Security" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "Delete account" })).toBeVisible();
    expect(vi.mocked(memberRequest).mock.calls.some(([path]) => path.startsWith(prefix))).toBe(false);
  });

  it("shows profile failures without submitting fabricated profile values", async () => {
    vi.mocked(memberRequest).mockRejectedValue(new Error("Profile unavailable"));
    show(<MemberAccountProfile makerspaceId={7} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Profile unavailable");
    expect(screen.queryByRole("button", { name: "Save changes" })).toBeNull();
  });

  it("replaces a stale profile draft when fresh server data arrives", async () => {
    const client = new QueryClient();
    vi.mocked(memberRequest).mockResolvedValue(profile);
    show(<MemberAccountProfile makerspaceId={7} />, "/", client);
    await screen.findByRole("textbox", { name: "Display name" });
    client.setQueryData(["member", "account", 7, "profile"], { ...profile, display_name: "New identity" });
    await waitFor(() => expect(screen.getByRole("textbox", { name: "Display name" })).toHaveValue("New identity"));
  });

  it("clears the previous identity's cached account before completing sign-in", async () => {
    const client = new QueryClient();
    client.setQueryData(["member", "account", 7, "profile"], { ...profile, display_name: "Previous person" });
    vi.mocked(refreshAccessToken).mockResolvedValue(false);
    vi.mocked(bootstrapTenant).mockResolvedValue({ makerspace: { id: 7 }, modules: ["membership", "member_accounts"], features: ["membership.self_service"] } as never);
    vi.mocked(memberRequest).mockImplementation(async (path) => path === "/auth/account/deletion" ? deletion
      : path.endsWith("/profile") ? profile : path.includes("/sessions") || path.startsWith("/member/organizations/") ? page([]) : { status: "active", renewal_cancelled_at: null });
    show(<MemberAccountPage />, "/", client);
    fireEvent.click(await screen.findByRole("button", { name: "Complete sign in" }));
    expect(await screen.findByRole("textbox", { name: "Display name" })).toHaveValue("Ada");
    expect(screen.queryByDisplayValue("Previous person")).toBeNull();
  });

  it("resets the leave notice when navigating to another makerspace", async () => {
    vi.mocked(bootstrapTenant).mockImplementation(async ({ slug } = {}) => ({ makerspace: { id: slug === "b" ? 8 : 7 }, modules: ["membership", "member_accounts"], features: ["membership.self_service"] } as never));
    vi.mocked(memberRequest).mockImplementation(async (path) => path === "/auth/account/deletion" ? deletion
      : path.endsWith("/profile") ? profile : path.includes("/sessions") || path.startsWith("/member/organizations/") ? page([]) : { status: "active", renewal_cancelled_at: null });
    show(<><Link to="/m/b/member/account?section=membership">Other space</Link><Routes><Route path="/m/:slug/member/account" element={<MemberAccountPage />} /></Routes></>, "/m/a/member/account?section=membership");
    fireEvent.click(await screen.findByRole("button", { name: /Leave makerspace/ }));
    fireEvent.change(screen.getByRole("textbox", { name: "Reason" }), { target: { value: "Moving" } });
    fireEvent.click(screen.getByRole("button", { name: "Confirm leave" }));
    await screen.findByText("You have left this makerspace. Your account remains available.");
    fireEvent.click(screen.getByRole("link", { name: "Other space" }));
    await screen.findByRole("button", { name: /Leave makerspace/ });
    expect(screen.queryByText("You have left this makerspace. Your account remains available.")).toBeNull();
  });
  // persona-fx-membership F8 (decision 2126).
  it("offers Cancel renewal to an active member while self-service is off", async () => {
    vi.mocked(bootstrapTenant).mockResolvedValue({ makerspace: { id: 7 }, modules: ["membership"], features: [] } as never);
    vi.mocked(memberRequest).mockImplementation(async path => path === "/auth/account/deletion" ? deletion : path === `${prefix}/membership` ? { status: "active", renewal_cancelled_at: null }
      : String(path).endsWith("/renewal") ? null : page([]));
    show(<Routes><Route path="/m/:slug/member/account" element={<MemberAccountPage />} /></Routes>, "/m/lab/member/account?section=membership");
    expect(await screen.findByRole("button", { name: /^Cancel renewal/ })).toBeEnabled();
    expect(screen.queryByText("Account self-service is disabled for this makerspace.")).toBeNull();
  });

  it("says when it could not find out whether a membership exists, and finds it on a retry (census D12)", async () => {
    vi.mocked(bootstrapTenant).mockResolvedValue({ makerspace: { id: 7 }, modules: ["membership"], features: [] } as never);
    let down = true;
    vi.mocked(memberRequest).mockImplementation(async path => {
      if (path === `${prefix}/membership` && down) throw new StructuredApiError(503, { detail: "Down" });
      return path === "/auth/account/deletion" ? deletion : path === `${prefix}/membership` ? { status: "active", renewal_cancelled_at: null }
        : String(path).endsWith("/renewal") ? null : page([]);
    });
    show(<Routes><Route path="/m/:slug/member/account" element={<MemberAccountPage />} /></Routes>, "/m/lab/member/account");
    const failed = await screen.findByText("Couldn't load all sections of your account. Try again.");
    down = false;
    fireEvent.click(within(failed.parentElement!).getByRole("button", { name: "Retry" }));
    expect(await screen.findByRole("button", { name: /^Cancel renewal/ })).toBeEnabled();
    expect(screen.queryByText(/Couldn't load all sections/)).toBeNull();
  });

  it("opens Membership, not Delete account, from the plain account link while self-service is off (persona-fx-membership-r2 F2)", async () => {
    vi.mocked(bootstrapTenant).mockResolvedValue({ makerspace: { id: 7 }, modules: ["membership"], features: [] } as never);
    let answer: (row: unknown) => void = () => {};
    vi.mocked(memberRequest).mockImplementation(async path => path === "/auth/account/deletion" ? deletion
      : path === `${prefix}/membership` ? new Promise(resolve => { answer = resolve; }) : String(path).endsWith("/renewal") ? null : page([]));
    show(<Routes><Route path="/m/:slug/member/account" element={<MemberAccountPage />} /></Routes>, "/m/lab/member/account");
    await waitFor(() => expect(vi.mocked(memberRequest)).toHaveBeenCalledWith(`${prefix}/membership`));
    expect(screen.queryByRole("heading", { name: "Delete account" })).toBeNull(); // not while the answer is on its way either
    answer({ status: "active", renewal_cancelled_at: null });
    expect(await screen.findByRole("button", { name: /^Cancel renewal/ })).toBeEnabled();
    expect(screen.queryByRole("heading", { name: "Delete account" })).toBeNull();
  });

  it("opens Your data when exports are the only available self-service section", async () => {
    vi.mocked(bootstrapTenant).mockResolvedValue({ makerspace: { id: 7, name: "Lab" }, modules: ["membership", "member_accounts"], features: ["membership.self_export"] } as never);
    vi.mocked(memberRequest).mockResolvedValue(page([]));
    show(<MemberAccountPage />);
    expect(await screen.findByRole("button", { name: "Request data export" })).toBeVisible();
    expect(screen.queryByRole("textbox", { name: "Display name" })).toBeNull();
    expect(vi.mocked(memberRequest).mock.calls.every(([path]) => !path.endsWith("/profile"))).toBe(true);
  });

  it("shows an export staff prepared where the space keeps the member's own export off", async () => {
    vi.mocked(bootstrapTenant).mockResolvedValue({ makerspace: { id: 7, name: "Lab" }, modules: ["membership", "member_accounts"], features: [] } as never);
    vi.mocked(memberRequest).mockImplementation(async path => path === "/auth/account/deletion" ? deletion : String(path).startsWith(`${prefix}/exports`)
      ? page([{ id: "j1", status: "available", created_at: "2026-03-03T10:00:00Z", expires_at: "2999-01-01T00:00:00Z", failure_detail: "" }]) : page([]));
    show(<Routes><Route path="/m/:slug/member/account" element={<MemberAccountPage />} /></Routes>, "/m/lab/member/account?section=data");
    expect(await screen.findByRole("button", { name: "Prepare download link" })).toBeVisible();
    expect(screen.queryByRole("button", { name: "Request data export" })).toBeNull();
  });

  it("offers account self-export only with member_accounts on, even on the data deep link", async () => {
    const bootstrap = (modules: string[]) => ({ makerspace: { id: 7, name: "Lab" }, modules, features: ["membership.self_export"] } as never);
    const path = "/m/lab/member/account?section=data";
    const pageRoute = <Routes><Route path="/m/:slug/member/account" element={<MemberAccountPage />} /></Routes>;
    vi.mocked(bootstrapTenant).mockResolvedValue(bootstrap(["membership"]));
    vi.mocked(memberRequest).mockImplementation(async url => url === "/auth/account/deletion" ? deletion : page([]));
    const off = show(pageRoute, path);
    await screen.findByRole("navigation", { name: "Your activity history" });
    expect(screen.queryByRole("link", { name: "Your data" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Request data export" })).toBeNull();
    expect(vi.mocked(memberRequest).mock.calls.some(([url]) => url.startsWith(`${prefix}/exports`))).toBe(false);
    off.unmount();

    vi.mocked(bootstrapTenant).mockResolvedValue(bootstrap(["membership", "member_accounts"]));
    show(pageRoute, path);
    expect(await screen.findByRole("button", { name: "Request data export" })).toBeVisible();
  });

  it("forgets private offline member data when signing out from Account", async () => {
    const forget = vi.spyOn(offlineCard, "forgetOfflineMemberData").mockImplementation(() => undefined);
    vi.mocked(logout).mockResolvedValue(undefined);
    vi.mocked(bootstrapTenant).mockResolvedValue({ makerspace: { id: 7, name: "Lab" }, modules: ["membership", "member_accounts"], features: ["membership.self_export"] } as never);
    vi.mocked(memberRequest).mockResolvedValue(page([]));
    show(<MemberAccountPage />);
    await screen.findByRole("button", { name: "Request data export" });
    fireEvent.click(screen.getAllByRole("button", { name: "Your account" })[0]);
    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
    await waitFor(() => expect(logout).toHaveBeenCalled());
    await waitFor(() => expect(forget).toHaveBeenCalled());
    forget.mockRestore();
  });

});

it("opens saved details within the router", async () => {
  vi.mocked(bootstrapTenant).mockResolvedValue({ makerspace: { id: 7 }, modules: [], features: [] } as never);
  vi.mocked(memberRequest).mockImplementation(async path => path === "/auth/account/deletion" ? deletion : page([]));
  show(<Routes>
    <Route path="/m/:slug/member/account" element={<MemberAccountPage />} />
    <Route path="/m/:slug/member/account/saved-details" element={<p>Saved details route</p>} />
  </Routes>, "/m/lab/member/account");
  fireEvent.click(await screen.findByRole("link", { name: "Saved details" }));
  expect(await screen.findByText("Saved details route")).toBeVisible();
});
