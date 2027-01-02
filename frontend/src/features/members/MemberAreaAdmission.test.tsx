import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useNavigate } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { StructuredApiError, bootstrapTenant, memberRequest, tenantPublicRequest } from "../../lib/api";
import { MemberArea } from "./MemberArea";
import { TenantProvider } from "../../lib/tenant";

vi.mock("../../lib/api", async (original) => ({ ...await original<typeof import("../../lib/api")>(), bootstrapTenant: vi.fn(), memberRequest: vi.fn(), tenantPublicRequest: vi.fn(), refreshAccessToken: vi.fn().mockResolvedValue(false), getAccessToken: vi.fn().mockReturnValue("") }));
// main.tsx always mounts TenantProvider; the join form's PricePreview reads it through useChargesOn (#184 G5, 14992cc1).
function show() {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={["/m/workshop/member"]}><TenantProvider><Routes><Route path="/m/:slug/member/*" element={<MemberArea />} /></Routes></TenantProvider></MemoryRouter></QueryClientProvider>);
}
beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(bootstrapTenant).mockResolvedValue({ makerspace: { id: 7, slug: "workshop", name: "Workshop", membership_policy: "request" }, modules: ["membership"] } as Awaited<ReturnType<typeof bootstrapTenant>>);
  vi.mocked(tenantPublicRequest).mockResolvedValue({ join_mode: "approval", vouches_required: 1, payment_timing: "before_activation", application_schema: null, joining_fee: "0.00", default_plan: null });
});
describe("applicant member dashboard", () => {
  it("clears private application answers when navigating to another makerspace", async () => {
    vi.mocked(bootstrapTenant).mockImplementation(({ slug } = {}) => Promise.resolve({ makerspace: { id: slug === "second" ? 8 : 7, slug: slug ?? "workshop", name: slug ?? "Workshop", membership_policy: "request" }, modules: ["membership"] }) as ReturnType<typeof bootstrapTenant>);
    vi.mocked(tenantPublicRequest).mockResolvedValue({ join_mode: "approval", vouches_required: 1, payment_timing: "after_activation", joining_fee: "0.00", default_plan: null, application_schema: [{ id: "why", label: "Why join?", type: "short_text", required: true, options: [] }] });
    vi.mocked(memberRequest).mockImplementation((path) => Promise.resolve(path === "/memberships/me" ? { memberships: [], requests: [] } : path === "/memberships/invitations" ? { invitations: [] } : path === "/auth/me" ? { email_verified: true } : []) as ReturnType<typeof memberRequest>);
    function SwitchSpace() {
      const navigate = useNavigate();
      return <><button onClick={() => navigate("/m/second/member")}>Switch space</button><MemberArea /></>;
    }
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={["/m/workshop/member"]}><TenantProvider><Routes><Route path="/m/:slug/member/*" element={<SwitchSpace />} /></Routes></TenantProvider></MemoryRouter></QueryClientProvider>);
    fireEvent.change(await screen.findByLabelText(/Why join/), { target: { value: "Private first-space answer" } });
    fireEvent.click(screen.getByRole("button", { name: "Switch space" }));
    await waitFor(() => expect(tenantPublicRequest).toHaveBeenCalledWith("second", "/public/second/membership-admission"));
    expect(await screen.findByLabelText(/Why join/)).toHaveValue("");
  });
  it("shows awaiting-payment and the offline debt to an applicant who is not yet a member", async () => {
    const admission = { id: 21, state: "awaiting_payment", admission_payment: { id: 8, status: "pending", amount: "25.00", currency: "usd" } };
    vi.mocked(memberRequest).mockImplementation((path) => Promise.resolve(
      path === "/memberships/me" ? { memberships: [], requests: [{ ...admission, kind: "join", makerspace: { id: 7, slug: "workshop", name: "Workshop" } }] }
        : path.endsWith("/admission") ? admission
        : path.endsWith("/payments?page=1") ? [{ id: 8, status: "pending", amount: "25.00", currency: "usd", subject_label: "Admission", online_payment_available: false }]
        : path === "/memberships/invitations" ? { invitations: [] }
        : path === "/auth/me" ? { email_verified: true } : [],
    ) as ReturnType<typeof memberRequest>);
    show();
    expect(await screen.findByText("Membership awaiting payment")).toBeVisible();
    fireEvent.click(within(screen.getByRole("navigation", { name: "Member portal" })).getByRole("link", { name: "Payments" }));
    expect(await screen.findByText("Pay at the space")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Request to join" })).toBeNull();
    await waitFor(() => expect(memberRequest).toHaveBeenCalledWith("/member/makerspaces/7/admission"));
    expect(memberRequest).not.toHaveBeenCalledWith("/member/makerspaces/7/activity");
  });
  it("shows a failed join once, next to its button, and offers Join as the main action (screens-05 F24)", async () => {
    vi.mocked(memberRequest).mockImplementation((path, init) => init?.method === "POST" ? Promise.reject(new StructuredApiError(400, { detail: "Joining is paused today." }))
      : Promise.resolve(path === "/memberships/me" ? { memberships: [], requests: [] } : path === "/memberships/invitations" ? { invitations: [] } : path === "/auth/me" ? { email_verified: true } : []) as ReturnType<typeof memberRequest>);
    const admissionTerms = { join_mode: "approval", vouches_required: 0, payment_timing: "after_activation", application_schema: null, joining_fee: "0.00", default_plan: null };
    vi.mocked(tenantPublicRequest).mockImplementation(async (_slug, path) => (path.endsWith("/membership-admission") ? admissionTerms
      : path.endsWith("/membership-plans") ? [] : { levels: [], units: [], selected: null, plan_ids: null }) as never);
    show();
    const join = await screen.findByRole("button", { name: "Request to join" });
    expect(screen.getByRole("link", { name: "Join" })).toHaveAttribute("href", "#join-form");
    fireEvent.click(join);
    expect(await screen.findAllByText("Joining is paused today.")).toHaveLength(1);
  });
  it("does not call admission endpoints when the membership module is off", async () => {
    vi.mocked(bootstrapTenant).mockResolvedValue({ makerspace: { id: 7, slug: "workshop", name: "Workshop", membership_policy: "request" }, modules: [] } as unknown as Awaited<ReturnType<typeof bootstrapTenant>>);
    vi.mocked(memberRequest).mockImplementation((path) => Promise.resolve(path === "/memberships/me" ? { memberships: [], requests: [] } : path === "/memberships/invitations" ? { invitations: [] } : path === "/auth/me" ? { email_verified: true } : []) as ReturnType<typeof memberRequest>);
    show();
    expect(await screen.findByRole("button", { name: "Request to join" })).toBeVisible();
    expect(tenantPublicRequest).not.toHaveBeenCalled();
    expect(memberRequest).not.toHaveBeenCalledWith("/member/makerspaces/7/admission");
  });
  it("allows a revoked member to reapply without offering vouching authority", async () => {
    vi.mocked(tenantPublicRequest).mockResolvedValue({ join_mode: "vouch", vouches_required: 1, payment_timing: "after_activation", application_schema: null, joining_fee: "0.00", default_plan: null });
    vi.mocked(memberRequest).mockImplementation((path) => Promise.resolve(path === "/memberships/me" ? { memberships: [{ makerspace: { slug: "workshop", name: "Workshop" }, membership_status: "revoked", role: "Member" }], requests: [] } : path === "/memberships/invitations" ? { invitations: [] } : path === "/auth/me" ? { email_verified: true } : []) as ReturnType<typeof memberRequest>);
    show();
    expect(await screen.findByRole("button", { name: "Request to join" })).toBeVisible();
    expect(screen.queryByRole("button", { name: "Record my vouch" })).toBeNull();
  });
});
