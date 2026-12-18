import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { apiError } from "../../../lib/api/errors";
import { StaffInvitationAcceptPage } from "../StaffInvitationAcceptPage";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async original => ({
  ...await original<typeof import("../../../lib/api")>(), memberRequest: request, refreshAccessToken: () => Promise.resolve(true),
}));
vi.mock("../../members/MemberAuthPanel", () => ({ MemberAuthPanel: () => null }));
const invitation = { token: "fake-invitation-token", makerspace_slug: "the-lab" };
const post = (body: object) => ["/auth/staff-invitations/accept", { method: "POST", body: JSON.stringify(body) }];
const code = "123456";

function mount() {
  const client = new QueryClient();
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}><MemoryRouter><StaffInvitationAcceptPage /></MemoryRouter></QueryClientProvider>);
  return invalidate;
}
async function enterCode() {
  fireEvent.click(await screen.findByRole("button", { name: "Email me a code" }));
  fireEvent.change(await screen.findByLabelText("6-digit code"), { target: { value: code } });
  fireEvent.click(screen.getByRole("button", { name: "Accept invitation" }));
}
beforeEach(() => {
  request.mockReset();
  window.history.replaceState({}, "", `/staff-invitations/accept#token=${invitation.token}&space=${invitation.makerspace_slug}`);
});
afterEach(() => window.history.replaceState({}, "", "/"));

it("posts the two invitation steps and refreshes staff authority after one confirmation", async () => {
  let finish!: (value: object) => void;
  request.mockResolvedValueOnce({ challenge_required: true, detail: "Sent." })
    .mockReturnValueOnce(new Promise<object>(resolve => { finish = resolve; }));
  const invalidate = mount();
  await enterCode();
  await waitFor(() => expect(screen.getByRole("button", { name: "Send a new code" })).toBeDisabled());
  fireEvent.click(screen.getByRole("button", { name: "Send a new code" }));
  expect(request.mock.calls).toEqual([post(invitation), post({ ...invitation, code })]);
  finish({ challenge_required: false, detail: "You now have a staff role at The Lab." });
  expect(await screen.findByRole("link", { name: "Open the staff console" })).toHaveAttribute("href", "/m/the-lab/admin");
  expect(invalidate).toHaveBeenCalledExactlyOnceWith({ queryKey: ["staff", "me"] });
  expect(window.location.hash).toBe("");
});

it("describes the invalid invitation code on its field without granting staff access", async () => {
  const detail = "That code is not right or has expired. Check it, or ask for a new one.";
  request.mockResolvedValueOnce({ challenge_required: true, detail: "Sent." })
    .mockRejectedValueOnce(apiError(400, { code: ["proof_failed"], detail: ["That code is not right or has expired."] }));
  const invalidate = mount();
  await enterCode();
  expect((await screen.findByRole("alert")).textContent).toBe(detail);
  expect(screen.getByLabelText("6-digit code")).toHaveAccessibleDescription(detail);
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(invalidate).not.toHaveBeenCalled();
});

it("shows the already-staff conflict and does not refresh authority", async () => {
  request.mockRejectedValueOnce(apiError(409, { code: "already_staff", detail: "You already have a staff role here." }));
  const invalidate = mount();
  fireEvent.click(await screen.findByRole("button", { name: "Email me a code" }));
  expect((await screen.findByRole("alert")).textContent).toBe("You already have a staff role in this makerspace.");
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(invalidate).not.toHaveBeenCalled();
});

it.each([
  [400, "invalid", "Unable to accept this invitation. Check the link or ask for a new one."],
  [401, "not_authenticated", "Authentication credentials were not provided."],
  [403, "invite_email_mismatch", "This invitation was sent to a different email address. Sign out and sign in with that account."],
  [404, "feature_disabled", "staff.invitations is turned off for this makerspace."],
  [404, "module_disabled", "email is turned off for this makerspace."],
  [423, "tenant_gated", "This makerspace is temporarily read-only. Try again later."],
] as const)("leaves staff authority untouched on invitation refusal %s %s", async (status, code, detail) => {
  request.mockRejectedValueOnce(apiError(status, { code, detail }));
  const invalidate = mount();
  fireEvent.click(await screen.findByRole("button", { name: "Email me a code" }));
  expect((await screen.findByRole("alert")).textContent).toBe(detail);
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(screen.queryByRole("link", { name: "Open the staff console" })).toBeNull();
  expect(invalidate).not.toHaveBeenCalled();
});
