import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { bootstrapTenant, memberRequest, publicV1Request, refreshAccessToken, staffRequest, StructuredApiError, tenantPublicRequest } from "../../lib/api";
import { TenantProvider } from "../../lib/tenant";
import { MemberArea } from "./MemberArea";

vi.mock("../../lib/api", async original => ({
  ...await original<typeof import("../../lib/api")>(),
  bootstrapTenant: vi.fn(), refreshAccessToken: vi.fn(), tenantPublicRequest: vi.fn(),
  memberRequest: vi.fn(), staffRequest: vi.fn(), publicV1Request: vi.fn(async () => ({})),
}));
vi.mock("../auth/SocialSignInButtons", () => ({ SocialSignInButtons: () => null }));

function show(tab = "") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[`/m/forge/member${tab}`]}>
    <TenantProvider><Routes><Route path="/m/:slug/member/*" element={<MemberArea />} /></Routes></TenantProvider>
  </MemoryRouter></QueryClientProvider>);
}

const request = vi.mocked(memberRequest);
const memberships = { memberships: [], requests: [] };
const profile = { username: "maker", email_verified: true, must_change_password: false };

beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(publicV1Request).mockResolvedValue({});
  vi.mocked(bootstrapTenant).mockResolvedValue({
    makerspace: { id: 7, slug: "forge", name: "Forge", membership_policy: "request" },
    modules: ["membership", "member_accounts"], features: [],
  } as unknown as Awaited<ReturnType<typeof bootstrapTenant>>);
  vi.mocked(refreshAccessToken).mockResolvedValue(true);
  vi.mocked(tenantPublicRequest).mockImplementation(async (_slug, path) => {
    if (path.endsWith("/membership-plans")) return [];
    if (path.endsWith("/member-units")) return { levels: [], units: [], selected: null, plan_ids: null };
    return { join_mode: "approval", payment_timing: "after_activation", joining_fee: "0.00" };
  });
});

it.each([true, false])("P4-1 replaces the member area until password rotation (session restored: %s)", async restoresSession => {
  let rotate = true;
  vi.mocked(refreshAccessToken).mockImplementation(async () => rotate || restoresSession);
  request.mockImplementation(async path => {
    if (path === "/memberships/me" && rotate) throw new StructuredApiError(403, { code: "permission_denied" });
    if (path === "/memberships/me") return memberships;
    if (path === "/auth/me") return { ...profile, must_change_password: rotate };
    if (path === "/memberships/invitations") return { invitations: [] };
    return [];
  });
  vi.mocked(staffRequest).mockImplementation(async () => { rotate = false; });
  show();

  expect(await screen.findByRole("heading", { name: "Set a new password" })).toBeVisible();
  expect(screen.queryByRole("navigation", { name: "Member portal" })).not.toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("Current password"), { target: { value: "temporary" } });
  fireEvent.change(screen.getByLabelText("New password"), { target: { value: "a-new-long-password" } });
  fireEvent.change(screen.getByLabelText("Confirm new password"), { target: { value: "a-new-long-password" } });
  fireEvent.click(screen.getByRole("button", { name: "Update password" }));

  if (restoresSession) {
    expect(await screen.findByRole("navigation", { name: "Member portal" })).toBeVisible();
  } else {
    expect(await screen.findByRole("heading", { name: "Member sign in" })).toBeVisible();
    expect(screen.queryByRole("heading", { name: "Set a new password" })).not.toBeInTheDocument();
  }
  expect(staffRequest).toHaveBeenCalledWith("/auth/change-password", {
    method: "POST", body: JSON.stringify({ current_password: "temporary", new_password: "a-new-long-password" }),
  });
});

it.each([true, false])("asks again when the check after the password change meets an outage (then signed in: %s; screens-08-r3 F3)", async signedIn => {
  let rotate = true;
  let outage = false;
  vi.mocked(refreshAccessToken).mockImplementation(async () => {
    if (outage) throw new StructuredApiError(503, { detail: "down" });
    return rotate || signedIn;
  });
  request.mockImplementation(async path => {
    if (path === "/memberships/me") return memberships;
    if (path === "/auth/me") return { ...profile, must_change_password: rotate };
    if (path === "/memberships/invitations") return { invitations: [] };
    return [];
  });
  vi.mocked(staffRequest).mockImplementation(async () => { rotate = false; outage = true; });
  show();
  fireEvent.change(await screen.findByLabelText("Current password"), { target: { value: "temporary" } });
  fireEvent.change(screen.getByLabelText("New password"), { target: { value: "a-new-long-password" } });
  fireEvent.change(screen.getByLabelText("Confirm new password"), { target: { value: "a-new-long-password" } });
  fireEvent.click(screen.getByRole("button", { name: "Update password" }));

  const retry = await screen.findByRole("button", { name: "Retry" });
  expect(screen.queryByRole("heading", { name: "Set a new password" })).not.toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "Member sign in" })).not.toBeInTheDocument();
  outage = false;
  fireEvent.click(retry);
  if (signedIn) expect(await screen.findByRole("navigation", { name: "Member portal" })).toBeVisible();
  else expect(await screen.findByRole("heading", { name: "Member sign in" })).toBeVisible();
  expect(screen.queryByRole("heading", { name: "Set a new password" })).not.toBeInTheDocument();
});

it.each(["forge", "another-space"])("P4-3 only a same-space waiting invitation replaces the join action (%s)", async (target) => {
  let claimed = false;
  request.mockImplementation(async path => {
    if (path === "/memberships/me") return memberships;
    if (path === "/auth/me") return profile;
    if (path === "/memberships/invitations") return { invitations: claimed ? [] : [{
      id: 14, makerspace: { slug: target, name: target }, inviter: null, auto_activates: false,
    }] };
    if (path === "/memberships/invitations/14/claim") { claimed = true; return { id: 14, outcome: "pending_approval" }; }
    return [];
  });
  show();

  if (target === "forge") {
    const accept = await screen.findByRole("button", { name: "Accept invitation" });
    expect(screen.queryByRole("button", { name: "Request to join" })).not.toBeInTheDocument();
    fireEvent.click(accept);
    await waitFor(() => expect(request).toHaveBeenCalledWith("/memberships/invitations/14/claim",
      { method: "POST", body: JSON.stringify({ application_answers: {} }) }));
  } else {
    expect(await screen.findByRole("button", { name: "Request to join" })).toBeVisible();
    expect(screen.queryByRole("button", { name: "Accept invitation" })).not.toBeInTheDocument();
  }
});

it("P4-5 verifies a signed-in unverified account before joining", async () => {
  let verified = false;
  request.mockImplementation(async path => {
    if (path === "/memberships/me") return memberships;
    if (path === "/auth/me") return { ...profile, email_verified: verified };
    if (path === "/memberships/invitations") return { invitations: [] };
    return [];
  });
  vi.mocked(staffRequest).mockImplementation(async path => { if (path.endsWith("/confirm")) verified = true; });
  show();

  fireEvent.click(await screen.findByRole("button", { name: "Send code" }));
  expect(screen.queryByRole("button", { name: "Request to join" })).not.toBeInTheDocument();
  expect(await screen.findByText("If the details are valid, a verification email has been sent.")).toBeVisible();
  fireEvent.change(screen.getByLabelText("Verification code"), { target: { value: "123456" } });
  fireEvent.click(screen.getByRole("button", { name: "Verify email" }));

  expect(await screen.findByRole("button", { name: "Request to join" })).toBeVisible();
  expect(staffRequest).toHaveBeenCalledWith("/auth/email-verification/confirm",
    { method: "POST", body: JSON.stringify({ code: "123456" }) });
});

it("P4-8 waits for session restoration before requesting member rows and payment data", async () => {
  let resolve!: (restored: boolean) => void;
  vi.mocked(refreshAccessToken).mockReturnValue(new Promise(settle => { resolve = settle; }));
  request.mockImplementation(async path => path === "/memberships/me" ? memberships
    : path === "/memberships/invitations" ? { invitations: [] } : path === "/auth/me" ? profile : []);
  show();
  const privatePaths = ["/memberships/me", "/member/archived-payments", "/member/makerspaces/7/payments?page=1"];
  await waitFor(() => expect(bootstrapTenant).toHaveBeenCalled());
  expect(request.mock.calls.filter(([path]) => privatePaths.includes(path))).toHaveLength(0);
  await act(async () => resolve(true));
  await waitFor(() => {
    for (const path of privatePaths.slice(0, 2)) expect(request).toHaveBeenCalledWith(path);
    expect(request).toHaveBeenCalledWith(privatePaths[2], { signal: expect.any(AbortSignal) });
  });
});

it("P4-7 removes the browser action after a legacy endpoint returns a native rail conflict", async () => {
  const charge = { id: 19, subject_label: "Membership dues", status: "pending", amount: "20.00",
    currency: "usd", checkout_url: "", online_payment_available: true, refunds: [] };
  request.mockImplementation(async path => {
    if (path === "/memberships/me") return memberships;
    if (path === "/memberships/invitations") return { invitations: [] };
    if (path === "/auth/me") return profile;
    if (path.endsWith("/payments?page=1")) return { count: 1, next: null, previous: null, results: [charge] };
    if (path.endsWith("/payments/19/checkout")) throw new StructuredApiError(409, { code: "payment_rail_conflict" });
    return [];
  });
  show("/payments");

  fireEvent.click(await screen.findByRole("button", { name: "Pay online" }));

  expect(await screen.findByText("Finish paying in the app.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Pay online" })).not.toBeInTheDocument();
  expect(request).toHaveBeenCalledWith("/member/makerspaces/7/payments/19/checkout", { method: "POST" });
});
