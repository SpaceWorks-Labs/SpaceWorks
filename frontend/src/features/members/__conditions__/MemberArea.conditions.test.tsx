import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useNavigate } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { bootstrapTenant, memberRequest, StructuredApiError, tenantPublicRequest } from "../../../lib/api";
import { TenantProvider } from "../../../lib/tenant";
import { MemberArea } from "../MemberArea";

vi.mock("../../../lib/api", async (original) => ({
  ...await original<typeof import("../../../lib/api")>(), bootstrapTenant: vi.fn(), memberRequest: vi.fn(),
  tenantPublicRequest: vi.fn(), refreshAccessToken: vi.fn().mockResolvedValue(false), getAccessToken: vi.fn().mockReturnValue(""),
}));
vi.mock("../MemberActivity", () => ({ MemberActivityPanel: () => null }));
vi.mock("../PartnerEvents", () => ({ PartnerEvents: () => null }));
vi.mock("../MemberProfilePanel", () => ({ MemberProfilePanel: () => null }));
vi.mock("../MemberCardPanel", () => ({ MemberCardPanel: () => null }));
vi.mock("../MemberDirectory", () => ({ MemberDirectory: () => null }));

const request = vi.mocked(memberRequest);
const makerspace = { id: 7, slug: "forge", name: "Forge", membership_policy: "request" };
const canonical = "This item doesn't exist or you can't access it.";
const actions = {
  join: { path: "/public/forge/membership-requests", name: "Request to join",
    options: { method: "POST", body: JSON.stringify({ application_answers: { why: "Use the laser" } }) } },
  waiver: { path: "/member/makerspaces/7/waiver/accept", name: "Accept waiver", options: { method: "POST", body: JSON.stringify({ version: "3" }) } },
  referral: { path: "/member/makerspaces/7/referrals", name: "Send referral",
    options: { method: "POST", body: JSON.stringify({ invite_email: "sam@example.test" }) } },
  claim: { path: "/memberships/invitations/19/claim", name: "Claim invitation",
    options: { method: "POST", body: JSON.stringify({ application_answers: { why: "Use the laser" } }) } },
  checkout: { path: "/member/makerspaces/7/payments/41/checkout", name: "Pay online", options: { method: "POST" } },
};
type Action = keyof typeof actions;

function SwitchSpace() {
  const navigate = useNavigate();
  return <><button type="button" onClick={() => navigate("/m/other/member")}>Switch space</button><MemberArea /></>;
}

function show(action: Action, submit: () => Promise<unknown>, { canRefer = true, rail = true } = {}) {
  vi.mocked(bootstrapTenant).mockImplementation(async ({ slug }) => ({
    makerspace: slug === "other" ? { ...makerspace, id: 8, slug: "other", name: "Other" } : makerspace,
    modules: ["member_accounts", "membership"], features: [],
  }) as unknown as Awaited<ReturnType<typeof bootstrapTenant>>);
  vi.mocked(tenantPublicRequest).mockImplementation(async (_slug, path) => {
    if (path.endsWith("/membership-admission")) return {
      join_mode: "approval", vouches_required: 0, payment_timing: "after_activation", joining_fee: "0.00", default_plan: null,
      application_schema: [{ id: "why", type: "short_text", label: "Why join?", options: [], required: true }],
    } as never;
    return (path.endsWith("/membership-plans") ? [] : { levels: [], units: [], selected: null, plan_ids: null }) as never;
  });
  request.mockImplementation((path, options) => {
    if (path === actions[action].path && options?.method === "POST") return submit() as never;
    if (path === "/memberships/me") return Promise.resolve({
      memberships: action === "join" || action === "claim" ? [] : [
        { makerspace, role: "Member", membership_status: "active", waiver_acceptance_required: true, can_refer: canRefer, referrals_enabled: true },
      ], requests: [],
    }) as never;
    if (path === "/memberships/invitations") return Promise.resolve({
      invitations: action === "claim" ? [{ id: 19, makerspace, inviter: "Jamie", auto_activates: false, role: null }] : [],
    }) as never;
    if (path.endsWith("/waiver")) return Promise.resolve({ has_waiver: true, version: "3", body: "Wear safety glasses." }) as never;
    if (path === "/auth/me") return Promise.resolve({ email_verified: true }) as never;
    if (path === "/member/project-notices") return Promise.resolve({ invites: [], added: [], blocks: [] }) as never;
    if (path.endsWith("/payments?page=1")) return Promise.resolve({ count: 1, next: null, previous: null, results: [{
      id: 41, status: "pending", subject_type: "booking", subject_label: "Laser booking", amount: "20.00", currency: "usd",
      checkout_url: "", online_payment_available: rail, refunds: [],
    }] }) as never;
    if (path === "/member/archived-payments") return Promise.resolve([]) as never;
    return Promise.resolve(null) as never;
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const location = action === "checkout" ? "/payments" : action === "claim" || action === "referral" ? "/account?section=invitations" : "";
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/m/forge/member" + location]}>
    <TenantProvider><Routes><Route path="/m/:slug/member/*" element={<SwitchSpace />} /></Routes></TenantProvider>
  </MemoryRouter></QueryClientProvider>);
  return client;
}

async function trigger(action: Action) {
  const button = await screen.findByRole("button", { name: actions[action].name });
  if (action === "referral") fireEvent.change(screen.getByLabelText("Invite email"), { target: { value: "sam@example.test" } });
  if (action === "join" || action === "claim") fireEvent.change(await screen.findByLabelText(/Why join/), { target: { value: "Use the laser" } });
  fireEvent.click(button);
}

beforeEach(() => { request.mockReset(); vi.mocked(tenantPublicRequest).mockReset(); });

it.each([
  ["join", { state: "requested", outcome: "pending_approval" }, "Sending…"],
  ["waiver", { accepted: true }, "Accept waiver"],
  ["referral", { state: "invited" }, "Sending…"],
  ["claim", { id: 19, outcome: "pending_approval" }, "Claiming…"],
  ["checkout", { checkout_url: "https://checkout.example.test/member" }, "Pay online"],
] as const)("%s sends one pending write and refreshes member data", async (action, response, pending) => {
  let finish: (value: unknown) => void = () => undefined;
  const client = show(action, () => new Promise(resolve => { finish = resolve; }));
  const invalidate = vi.spyOn(client, "invalidateQueries");
  await trigger(action);
  const busy = await screen.findByRole("button", { name: pending });
  await waitFor(() => expect(busy).toBeDisabled());
  fireEvent.click(busy);
  const { path, options } = actions[action];
  expect(request.mock.calls.filter(([, init]) => init?.method === "POST")).toEqual([[path, options]]);
  const assign = vi.fn();
  if (action === "checkout") vi.stubGlobal("location", { ...window.location, assign });
  try {
    finish(response);
    await waitFor(() => expect(client.getMutationCache().getAll()[0]?.state.status).toBe("success"));
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["member"] });
    if (action === "checkout") expect(assign).toHaveBeenCalledWith("https://checkout.example.test/member");
  } finally {
    vi.unstubAllGlobals();
    window.history.replaceState(null, "", window.location.pathname + window.location.search);
  }
});

it.each([
  ["join", 400, "membership_request_exists", "An open membership request already exists.", "An open membership request already exists."],
  ["join", 400, "membership_plan_choice_unavailable", "This makerspace does not offer a choice of plan.", "This makerspace does not offer a choice of plan."],
  ["join", 400, "membership_invite_link_invalid", "This invite link is not valid.", "This invite link is not valid."],
  ["join", 400, "membership_plan_closed", "This plan is not taking new members.", "This plan is not taking new members."],
  ["join", 400, "membership_invite_required", "This makerspace is invite-only.", "This makerspace is invite-only."],
  ["join", 404, "module_disabled", "membership is turned off for this makerspace.", "membership is turned off for this makerspace."],
  ["join", 429, "throttled", "Request was throttled.", "Request was throttled."],
  ["waiver", 400, "invalid", "This makerspace has no active waiver.", "This makerspace has no active waiver."],
  ["waiver", 403, "permission_denied", "You do not have permission to perform this action.", "You do not have permission to perform this action."],
  ["referral", 403, "permission_denied", "You do not have permission to perform this action.", "You do not have permission to perform this action."],
  ["referral", 400, "conflict", "An open invitation already exists.", "An open invitation already exists."],
  ["referral", 400, "invalid", "This person is already an active member.", "This person is already an active member."],
  ["referral", 404, "module_disabled", "membership is turned off for this makerspace.", "membership is turned off for this makerspace."],
  ["claim", 400, "membership_invitation_unclaimable", "Invitation is not claimable.", "Invitation is not claimable."],
  ["claim", 404, "not_found", "Not found.", canonical],
  ["claim", 404, "module_disabled", "membership is turned off for this makerspace.", "membership is turned off for this makerspace."],
  ["checkout", 404, "not_found", "Not found.", canonical],
  ["checkout", 404, "module_disabled", "payments is turned off for this makerspace.", "payments is turned off for this makerspace."],
  ["checkout", 409, "payment_rail_conflict", "The payment already uses a different online payment rail.", "This charge is already being paid in the app. Finish paying there, or pay at the space."],
] as const)("%s shows %s %s without Retry (%s)", async (action, status, code, detail, copy) => {
  const client = show(action, () => Promise.reject(new StructuredApiError(status, { code, detail })));
  await trigger(action);
  await waitFor(() => expect(screen.getAllByText(copy).some(node => node.closest('[role="alert"]'))).toBe(true));
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status, code });
  expect(screen.queryByRole("button", { name: /^Retry/ })).toBeNull();
  const { path, options } = actions[action];
  expect(request.mock.calls.filter(([, init]) => init?.method === "POST")).toEqual([[path, options]]);
});

it.each([
  ["join", "Retry"], ["waiver", "Retry"], ["referral", "Retry"], ["claim", "Retry"], ["checkout", "Retry"],
] as const)("%s keeps Retry for a service outage and resends the same request", async (action, retryLabel) => {
  const submit = vi.fn().mockRejectedValueOnce(new StructuredApiError(503, { code: "tenant_migration_gate_unavailable", detail: "Service unavailable." }))
    .mockResolvedValueOnce(action === "checkout" ? { checkout_url: "https://checkout.example.test/member" } : { state: "requested", outcome: "pending_approval" });
  const client = show(action, submit);
  await trigger(action);
  await waitFor(() => expect(screen.getAllByText("Service unavailable.").some(node => node.closest('[role="alert"]'))).toBe(true));
  const retry = screen.getByRole("button", { name: retryLabel });
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 503, code: "tenant_migration_gate_unavailable" });
  if (action === "checkout") vi.stubGlobal("location", { ...window.location, assign: vi.fn() });
  try {
    fireEvent.click(retry);
    await waitFor(() => expect(submit).toHaveBeenCalledTimes(2));
    const { path, options } = actions[action];
    expect(request.mock.calls.filter(([, init]) => init?.method === "POST")).toEqual([[path, options], [path, options]]);
    await waitFor(() => expect(client.getMutationCache().getAll()[1]?.state.status).toBe("success"));
  } finally {
    vi.unstubAllGlobals();
    window.history.replaceState(null, "", window.location.pathname + window.location.search);
  }
});

it("hides referral submission when the member lacks authority", async () => {
  const submit = vi.fn();
  show("referral", submit, { canRefer: false });
  expect(await screen.findByText("No pending invitations for this makerspace.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Send referral" })).toBeNull();
  expect(submit).not.toHaveBeenCalled();
});

it("clears a failed membership application and its Retry on a makerspace change", async () => {
  const submit = vi.fn().mockRejectedValue(new StructuredApiError(503, {
    code: "tenant_migration_gate_unavailable", detail: "Service unavailable.",
  }));
  const client = show("join", submit);
  await trigger("join");
  await waitFor(() => expect(screen.getAllByText("Service unavailable.").some(node => node.closest('[role="alert"]'))).toBe(true));
  expect(screen.getByRole("button", { name: "Retry" })).toBeVisible();
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 503, code: "tenant_migration_gate_unavailable" });
  fireEvent.click(screen.getByRole("button", { name: "Switch space" }));
  expect(await screen.findByLabelText(/Why join/)).toHaveValue("");
  expect(screen.queryByText("Service unavailable.")).toBeNull();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(request.mock.calls.filter(([, init]) => init?.method === "POST")).toEqual([[actions.join.path, actions.join.options]]);
});
