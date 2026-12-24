import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactElement } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

// line-web-03-r3 F5 and F6: the provider's factor token travels with the code, and a recovery code
// is offered only behind a first factor already proved (the password or the provider sign-in).
const mocks = vi.hoisted(() => ({ request: vi.fn(), social: vi.fn() }));
vi.mock("../../lib/api", async original => ({
  ...await original<typeof import("../../lib/api")>(),
  memberRequest: mocks.request, staffRequest: mocks.request, getAccessToken: () => "",
}));
vi.mock("./reauthenticationSocial", () => ({ reauthenticateMemberSocial: vi.fn(), reauthenticateSocial: mocks.social }));
vi.mock("./passkeys/webauthn", async original => ({
  ...await original<typeof import("./passkeys/webauthn")>(), passkeysSupported: () => false,
}));

import { requestReauthentication } from "../../lib/api/reauthentication";
import { ReauthenticationDialog } from "./ReauthenticationDialog";
import { AccountDeletionReauthentication } from "../members/AccountDeletionReauthentication";

const STATUS = { verified: false, password_available: true, mfa_enabled: true, passkey_available: false, providers: ["oidc:makers"] };
const mount = (element: ReactElement) => render(<QueryClientProvider client={new QueryClient({
  defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>{element}</QueryClientProvider>);
const posted = () => mocks.request.mock.calls.filter(([, init]) => init?.method === "POST")
  .map(([path, init]) => [path, JSON.parse(String(init.body))]);
const status = (value: object) => mocks.request.mockImplementation(async (_path: string, init?: RequestInit) =>
  init?.method === "POST" ? { verified: true, expires_in: 600 } : value);

async function open() {
  mount(<ReauthenticationDialog />);
  let verified: Promise<boolean> = Promise.resolve(false);
  act(() => { verified = requestReauthentication(); });
  await screen.findByRole("dialog");
  return () => verified;
}

beforeEach(() => { mocks.request.mockReset(); mocks.social.mockReset(); });

describe("ReauthenticationDialog provider factor", () => {
  it("sends the authenticator code with the provider's factor token, never to /auth/reauth", async () => {
    status(STATUS);
    mocks.social.mockResolvedValue({ verified: false, mfa_required: true, factor_required: "totp", factor_token: "tok", expires_in: 300 });
    const verified = await open();
    fireEvent.click(await screen.findByRole("button", { name: "Verify with makers" }));
    expect(await screen.findByText("That account is confirmed. Enter a new code from your authenticator app to finish.")).toBeInTheDocument();
    expect(screen.queryByLabelText("Current password")).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Authenticator code"), { target: { value: "123456" } });
    fireEvent.click(screen.getByRole("button", { name: "Verify identity" }));
    await waitFor(() => expect(posted()).toEqual([["/auth/reauth/social/factor", { token: "tok", code: "123456" }]]));
    await expect(verified()).resolves.toBe(true);
  });

  it("offers a recovery code in the provider's authenticator step", async () => {
    status({ ...STATUS, password_available: false });
    mocks.social.mockResolvedValue({ verified: false, factor_required: "totp", factor_token: "tok", expires_in: 300 });
    await open();
    fireEvent.click(await screen.findByRole("button", { name: "Verify with makers" }));
    fireEvent.click(await screen.findByRole("button", { name: "Use a recovery code instead" }));
    fireEvent.change(screen.getByLabelText("Recovery code"), { target: { value: "0123456789ABCDEF0123" } });
    fireEvent.click(screen.getByRole("button", { name: "Verify identity" }));
    await waitFor(() => expect(posted()).toEqual([["/auth/reauth/social/factor", { token: "tok", code: "0123456789abcdef0123" }]]));
  });

  it("does not offer a recovery code for a phone factor", async () => {
    status(STATUS);
    mocks.social.mockResolvedValue({ verified: false, factor_required: "phone", factor_token: "tok", expires_in: 300 });
    await open();
    fireEvent.click(await screen.findByRole("button", { name: "Verify with makers" }));
    expect(await screen.findByLabelText("Verification code")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Use a recovery code instead" })).not.toBeInTheDocument();
  });
});

it("names providers as people know them (screens-08 F15)", async () => {
  status({ ...STATUS, providers: ["google", "github"] });
  await open();
  expect(await screen.findByRole("button", { name: "Verify with Google" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Verify with GitHub" })).toBeInTheDocument();
});

describe("recovery code needs a first factor", () => {
  it("is not offered to a passwordless account in the dialog", async () => {
    status({ ...STATUS, password_available: false });
    await open();
    expect(await screen.findByLabelText("Authenticator code")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Use a recovery code instead" })).not.toBeInTheDocument();
  });

  it("is not offered for an authenticator-only deletion check", () => {
    mount(<AccountDeletionReauthentication methods={["totp"]} onVerified={vi.fn()} />);
    expect(screen.queryByRole("button", { name: "Use a recovery code instead" })).not.toBeInTheDocument();
  });

  it("is still offered beside the password", () => {
    mount(<AccountDeletionReauthentication methods={["totp", "password"]} onVerified={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Use a recovery code instead" })).toBeInTheDocument();
  });
});
