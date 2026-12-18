import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { staffRequest } from "../../lib/api";
import { MembershipAdmissionReview, type ReviewMembershipRequest } from "./MembershipAdmissionReview";

vi.mock("../../lib/api", async (importOriginal) => ({ ...(await importOriginal<typeof import("../../lib/api")>()), staffRequest: vi.fn() }));

const row = (extra: Partial<ReviewMembershipRequest> = {}) => ({
  id: 31, kind: "request", state: "requested", user: { id: 4, username: "asha" }, invite_email: "", assigned_role: null,
  decision_note: "", created_at: "2026-11-01T10:00:00Z", decided_at: null, changes_rounds: 0, changes_note: "", ...extra,
}) as unknown as ReviewMembershipRequest;

function show(request: ReviewMembershipRequest, props: { holdRequests?: boolean; askChanges?: boolean } = {}) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const onChanged = vi.fn();
  render(<QueryClientProvider client={client}><MembershipAdmissionReview row={request} makerspaceId={9} manageable canViewFinance={false}
    canRecordPayment={false} canWaive={false} approvePending={false} declinePending={false} selectedRole={1}
    onApprove={vi.fn()} onDecline={vi.fn()} askChanges={props.askChanges ?? false} holdRequests={props.holdRequests ?? false} onChanged={onChanged} /></QueryClientProvider>);
  return onChanged;
}

beforeEach(() => { vi.mocked(staffRequest).mockReset(); });

describe("hold, resume and the join-order states (decision 975)", () => {
  it("puts an application on hold with a note and an optional date", async () => {
    vi.mocked(staffRequest).mockResolvedValue({ id: 31, state: "held" });
    const onChanged = show(row(), { holdRequests: true });
    fireEvent.click(screen.getByRole("button", { name: "Put on hold" }));
    const confirm = screen.getAllByRole("button", { name: "Put on hold" }).at(-1)!;
    expect(confirm).toBeDisabled();
    fireEvent.change(screen.getByLabelText(/Why is it on hold/), { target: { value: "Waiting for a reference" } });
    fireEvent.change(screen.getByLabelText(/Resume on/), { target: { value: "2026-12-24" } });
    fireEvent.click(confirm);
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/9/join-requests/31/hold", expect.objectContaining({ method: "POST" })));
    const body = JSON.parse(vi.mocked(staffRequest).mock.calls[0][1]!.body as string);
    expect(body.note).toBe("Waiting for a reference");
    expect(body.until).toMatch(/^2026-12-2[345]T/);
    await waitFor(() => expect(onChanged).toHaveBeenCalled());
  });

  it("offers no hold button while the switch is off", () => {
    show(row());
    expect(screen.queryByRole("button", { name: "Put on hold" })).toBeNull();
  });

  it("a held application shows its note and resumes", async () => {
    vi.mocked(staffRequest).mockResolvedValue({ id: 31, state: "requested" });
    const onChanged = show(row({ state: "held", hold_note: "Pause", hold_until: null } as Partial<ReviewMembershipRequest>));
    expect(screen.getByText(/On hold\. Your note: .Pause./)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Resume" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/9/join-requests/31/unhold", { method: "POST" }));
    await waitFor(() => expect(onChanged).toHaveBeenCalled());
  });

  it("an accepted application shows the form deadline and cannot be approved yet", () => {
    show(row({ state: "accepted_awaiting_form", form_due_at: "2026-12-01T12:00:00Z" } as Partial<ReviewMembershipRequest>), { holdRequests: true });
    expect(screen.getByText(/Waiting for the applicant to complete the form by/)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
    expect(screen.getByRole("button", { name: "Put on hold" })).toBeVisible();
  });

  it("allows asking for changes until the third round has been used", () => {
    show(row({ changes_rounds: 2 } as Partial<ReviewMembershipRequest>), { askChanges: true });
    expect(screen.getByRole("button", { name: "Ask for changes" })).toBeVisible();
  });

  it("stops offering changes after three rounds", () => {
    show(row({ changes_rounds: 3 } as Partial<ReviewMembershipRequest>), { askChanges: true });
    expect(screen.queryByRole("button", { name: "Ask for changes" })).toBeNull();
  });
});
