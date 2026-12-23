import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

// line-web-03-r4 F1: a provider sign-in that is not fresh asks for an emailed or SMS code; the code
// goes back with the provider flow's token so a passwordless account can enroll an authenticator.
const mocks = vi.hoisted(() => ({ request: vi.fn(), social: vi.fn() }));
vi.mock("../../lib/api", async original => ({
  ...await original<typeof import("../../lib/api")>(), staffRequest: mocks.request, getAccessToken: () => "",
}));
vi.mock("./reauthenticationSocial", () => ({ reauthenticateSocial: mocks.social }));

import { PasswordlessMfaProof } from "./PasswordlessMfaProof";

const STATUS = { verified: false, password_available: false, mfa_enabled: false, passkey_available: false, providers: ["oidc:makers"] };
const posted = () => mocks.request.mock.calls.filter(([, init]) => init?.method === "POST")
  .map(([path, init]) => [path, JSON.parse(String(init.body))]);

beforeEach(() => {
  mocks.request.mockReset(); mocks.social.mockReset();
  mocks.request.mockImplementation(async (_path: string, init?: RequestInit) =>
    init?.method === "POST" ? { verified: true, mfa_required: false, expires_in: 600 } : STATUS);
});

describe("PasswordlessMfaProof provider factor", () => {
  it("asks for the emailed code and sends it with the provider's factor token", async () => {
    mocks.social.mockResolvedValue({ verified: false, mfa_required: false, factor_required: "email_code", factor_token: "tok", expires_in: 600 });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
    const invalidate = vi.spyOn(client, "invalidateQueries");
    render(<QueryClientProvider client={client}><PasswordlessMfaProof /></QueryClientProvider>);
    fireEvent.click(await screen.findByRole("button", { name: "Verify with oidc:makers" }));
    expect(await screen.findByText("Enter the verification code sent to your email.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Use a recovery code instead" })).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Verification code"), { target: { value: "123456" } });
    fireEvent.click(screen.getByRole("button", { name: "Verify identity" }));
    await waitFor(() => expect(posted()).toEqual([["/auth/reauth/social/factor", { token: "tok", code: "123456" }]]));
    expect(await screen.findByText("Identity verified. You can enroll an authenticator now.")).toBeInTheDocument();
    expect(screen.queryByLabelText("Verification code")).not.toBeInTheDocument();
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["reauthentication-status"] });
  });

  it("names the phone for an SMS factor", async () => {
    mocks.social.mockResolvedValue({ verified: false, factor_required: "phone", factor_token: "tok", expires_in: 300 });
    render(<QueryClientProvider client={new QueryClient()}><PasswordlessMfaProof /></QueryClientProvider>);
    fireEvent.click(await screen.findByRole("button", { name: "Verify with oidc:makers" }));
    expect(await screen.findByText("Enter the verification code sent to your phone.")).toBeInTheDocument();
    expect(screen.getByLabelText("Verification code")).toBeInTheDocument();
  });
});
