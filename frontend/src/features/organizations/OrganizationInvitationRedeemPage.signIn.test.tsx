import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

// UIUX-AUDIT-1.0.0 (UX-A): the invitation page had its own username/password form, so an account
// that answers with a two-step challenge (or uses a passkey, social or phone login) could never
// redeem. It now uses the shared member sign-in panel, which handles every sign-in method.
const api = vi.hoisted(() => ({ staffRequest: vi.fn(), refreshAccessToken: vi.fn(), fetchMe: vi.fn(), publicV1Request: vi.fn(), setAccessToken: vi.fn() }));
vi.mock("../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../lib/api")>("../../lib/api"), ...api }));
vi.mock("../auth/SocialSignInButtons", () => ({ SocialSignInButtons: () => null }));

import { StructuredApiError } from "../../lib/api";
import { OrganizationInvitationRedeemPage } from "./OrganizationInvitationRedeemPage";

const mount = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { mutations: { retry: false } } })}>
  <MemoryRouter initialEntries={["/organization-invitations/redeem/tok"]}>
    <Routes><Route path="/organization-invitations/redeem/:token" element={<OrganizationInvitationRedeemPage />} /></Routes>
  </MemoryRouter>
</QueryClientProvider>);

beforeEach(() => {
  vi.clearAllMocks();
  api.refreshAccessToken.mockResolvedValue(false);
  api.fetchMe.mockResolvedValue({ id: 1, username: "member" });
  api.staffRequest.mockResolvedValue({});
  api.publicV1Request.mockResolvedValue({});
});

function signIn(loginAnswer: unknown) {
  api.publicV1Request.mockImplementation((path: string) => path === "/auth/login" ? Promise.resolve(loginAnswer) : Promise.resolve({}));
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: "member@example.org" } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: "secret-pass-1" } });
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
}

it("signs a signed-out visitor in with the shared panel, then redeems once", async () => {
  mount();
  expect(await screen.findByText(/Sign in to bind this single-use invitation/)).toBeVisible();
  expect(screen.queryByLabelText("Username or email")).toBeNull();
  signIn({ access: "token", user: { id: 1 } });
  expect(await screen.findByRole("heading", { name: "You're in" })).toBeVisible();
  expect(api.staffRequest).toHaveBeenCalledTimes(1);
  expect(api.staffRequest).toHaveBeenCalledWith("/auth/organization-invitations/redeem/", expect.objectContaining({ method: "POST" }));
});

it("offers sign-in if the restored session is refused the account", async () => {
  api.refreshAccessToken.mockResolvedValue(true);
  api.fetchMe.mockRejectedValueOnce(new StructuredApiError(401, { detail: "Not signed in.", code: "token_not_valid" }));
  mount();

  expect(await screen.findByText(/Sign in to bind this single-use invitation/)).toBeVisible();
  expect(api.fetchMe).toHaveBeenCalledTimes(1);
  expect(api.staffRequest).not.toHaveBeenCalled();
});

// screens-08-r2 F1
it("offers another try, not a sign-in, when the account could not be fetched", async () => {
  api.refreshAccessToken.mockResolvedValue(true);
  api.fetchMe.mockRejectedValueOnce(new Error("Profile lookup failed"));
  mount();

  fireEvent.click(await screen.findByRole("button", { name: "Retry" }));
  await waitFor(() => expect(api.staffRequest).toHaveBeenCalledWith("/auth/organization-invitations/redeem/", expect.anything()));
  expect(api.fetchMe).toHaveBeenCalledTimes(2);
  expect(screen.queryByLabelText("Password")).toBeNull();
});

it("continues to the two-step sign-in step instead of doing nothing", async () => {
  mount();
  await screen.findByText(/Sign in to bind this single-use invitation/);
  signIn({ mfa_required: true, challenge: "c1", purpose: "risk", factors: ["email_code"] });
  await waitFor(() => expect(screen.queryByLabelText("Password")).toBeNull());
  expect(api.staffRequest).not.toHaveBeenCalled();
});
