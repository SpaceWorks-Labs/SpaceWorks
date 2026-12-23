import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactElement } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

// line-web-03-r2 F8 (decision 2097): every re-auth dialog that asks for an authenticator code also
// offers a recovery code and sends it as the `code` the server spends once.
const mocks = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../lib/api", async original => ({
  ...await original<typeof import("../../lib/api")>(),
  memberRequest: mocks.request, staffRequest: mocks.request, getAccessToken: () => "",
}));
vi.mock("./reauthenticationSocial", () => ({ reauthenticateMemberSocial: vi.fn(), reauthenticateSocial: vi.fn() }));
vi.mock("./passkeys/webauthn", async original => ({
  ...await original<typeof import("./passkeys/webauthn")>(), passkeysSupported: () => false,
}));

import { requestReauthentication } from "../../lib/api/reauthentication";
import { ReauthenticationDialog } from "./ReauthenticationDialog";
import { AccountDeletionReauthentication } from "../members/AccountDeletionReauthentication";

const BACKUP = "0123456789abcdef0123";
const mount = (element: ReactElement) => render(<QueryClientProvider client={new QueryClient({
  defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>{element}</QueryClientProvider>);
const posted = () => mocks.request.mock.calls.filter(([, init]) => init?.method === "POST")
  .map(([path, init]) => [path, JSON.parse(String(init.body))]);

beforeEach(() => {
  mocks.request.mockReset();
  mocks.request.mockImplementation(async (_path: string, init?: RequestInit) => init?.method === "POST"
    ? { verified: true, expires_in: 600 }
    : { verified: false, password_available: true, mfa_enabled: true, passkey_available: false, providers: [] });
});

describe("ReauthenticationDialog recovery code", () => {
  it("offers a recovery code and sends it as the code", async () => {
    mount(<ReauthenticationDialog />);
    act(() => { void requestReauthentication(); });
    fireEvent.click(await screen.findByRole("button", { name: "Use a recovery code instead" }));
    fireEvent.change(screen.getByLabelText("Current password"), { target: { value: "pw" } });
    fireEvent.change(screen.getByLabelText("Recovery code"), { target: { value: " 0123 4567-89AB cdef 0123 " } });
    fireEvent.click(screen.getByRole("button", { name: "Verify identity" }));
    await waitFor(() => expect(posted()).toEqual([["/auth/reauth", { password: "pw", code: BACKUP }]]));
  });

  it("keeps the six-digit authenticator code as typed", async () => {
    mount(<ReauthenticationDialog />);
    act(() => { void requestReauthentication(); });
    fireEvent.change(await screen.findByLabelText("Authenticator code"), { target: { value: "123456" } });
    expect(screen.getByLabelText("Authenticator code")).toHaveAttribute("maxLength", "6");
    fireEvent.change(screen.getByLabelText("Current password"), { target: { value: "pw" } });
    fireEvent.click(screen.getByRole("button", { name: "Verify identity" }));
    await waitFor(() => expect(posted()).toEqual([["/auth/reauth", { password: "pw", code: "123456" }]]));
  });
});

describe("account deletion recovery code", () => {
  it("offers a recovery code for the authenticator method and sends it", async () => {
    mount(<AccountDeletionReauthentication methods={["totp", "password"]} onVerified={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Use a recovery code instead" }));
    fireEvent.change(screen.getByLabelText("Current password"), { target: { value: "pw" } });
    const field = screen.getByLabelText("Recovery code");
    expect(field).not.toHaveAttribute("pattern");
    fireEvent.change(field, { target: { value: BACKUP } });
    fireEvent.click(screen.getByRole("button", { name: "Verify identity for deletion" }));
    await waitFor(() => expect(posted()).toEqual([["/auth/reauth", { password: "pw", code: BACKUP }]]));
  });

  it("does not offer it for a phone code", () => {
    mount(<AccountDeletionReauthentication methods={["phone"]} onVerified={vi.fn()} />);
    expect(screen.queryByRole("button", { name: "Use a recovery code instead" })).not.toBeInTheDocument();
  });
});
