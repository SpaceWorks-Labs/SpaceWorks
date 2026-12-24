import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../lib/api/errors";
import { MembershipAdmissionReview, type ReviewMembershipRequest } from "./MembershipAdmissionReview";
import { OrganizationProfileForm } from "./OrganizationProfileForm";
import type { OrganizationDetail } from "./organizationsApi";
import { SpaceRestoreFlow } from "./SpaceRestoreFlow";
import { WebsiteEmbedOrigins } from "./WebsiteEmbedOrigins";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<object>(), staffRequest }));

beforeEach(() => { staffRequest.mockReset(); });
function show(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
  return client;
}

it("keeps the live restore progress when one check of it fails (F22)", async () => {
  staffRequest.mockResolvedValue({ id: "r1", makerspace: 7, makerspace_slug: "lab", makerspace_name: "Lab", stage: "applying", preview: {},
    progress: { step: "restoring", percent: 40 }, report: {}, error_code: "", error_detail: "", blocked: false });
  const client = show(<SpaceRestoreFlow restoreId="r1" onClose={() => {}} />);
  expect(await screen.findByRole("progressbar", { name: "Restore progress" })).toHaveValue(40);
  staffRequest.mockRejectedValue(new StructuredApiError(500, { detail: "down" }));
  await act(async () => { await client.refetchQueries({ queryKey: ["space-restore", "r1"] }); });
  expect(await screen.findByText(/Could not refresh the progress\./)).toBeVisible();
  expect(screen.getByRole("progressbar", { name: "Restore progress" })).toHaveValue(40);
});

it("offers Save for embed addresses only when they changed (F34)", async () => {
  staffRequest.mockResolvedValue({ origins: ["https://partner.example"] });
  show(<WebsiteEmbedOrigins makerspaceId={7} />);
  const box = await screen.findByDisplayValue("https://partner.example");
  const save = screen.getByRole("button", { name: /^Save/ });
  expect(save).toBeDisabled();
  fireEvent.change(box, { target: { value: "https://other.example" } });
  await waitFor(() => expect(save).toBeEnabled());
});

it("warns that a new organization address breaks the old links (F34)", () => {
  show(<OrganizationProfileForm organization={{ id: 4, name: "Guild", slug: "guild", description: "", website: "", public_profile_enabled: true,
    governance_actions: ["manage_organization_profile"] } as unknown as OrganizationDetail} />);
  expect(screen.queryByText(/stop working when you save/)).toBeNull();
  fireEvent.change(screen.getByRole("textbox", { name: "Public slug" }), { target: { value: "makers" } });
  expect(screen.getByText(/Links to \/o\/guild stop working when you save/)).toBeVisible();
});

it("says why Approve is not ready (F32)", () => {
  const row = { id: 21, state: "requested", kind: "request", invite_email: "", user: { id: 2, username: "applicant", email: "" }, assigned_role: null,
    created_at: "2026-10-10T12:00:00Z", application_answers: null, vouches: [], admission_payment: null } as unknown as ReviewMembershipRequest;
  show(<MembershipAdmissionReview row={row} makerspaceId={7} manageable canViewFinance={false} canRecordPayment={false} canWaive={false}
    approvePending={false} declinePending={false} selectedRole={null} onApprove={vi.fn()} onDecline={vi.fn()} />);
  expect(screen.getByRole("button", { name: "Approve" })).toHaveAccessibleDescription(/member role/);
});
