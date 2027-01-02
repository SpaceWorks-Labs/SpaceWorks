// line-web-01-r2 F7: regression tests for round-1 fixes in the sign-in and account-security screens. Each `it` names
// the finding it guards and fails if that fix is reverted.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  publicV1Request: vi.fn(), setAccessToken: vi.fn(), clearAccessToken: vi.fn(),
  beginSupabase: vi.fn(), finishFirebaseRedirect: vi.fn(),
  listPasskeys: vi.fn(), registerPasskey: vi.fn(), removePasskey: vi.fn(), renamePasskey: vi.fn(), reauthenticateWithPasskey: vi.fn(),
  reauthenticationStatus: vi.fn(), verifyIdentity: vi.fn(), requestEnrollmentEmail: vi.fn(),
}));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(),
  publicV1Request: mocks.publicV1Request, setAccessToken: mocks.setAccessToken, clearAccessToken: mocks.clearAccessToken }));
vi.mock("./hostedIdp", async original => ({ ...await original<typeof import("./hostedIdp")>(),
  beginSupabase: mocks.beginSupabase, finishFirebaseRedirect: mocks.finishFirebaseRedirect }));
vi.mock("./passkeys/passkeyApi", () => ({ listPasskeys: mocks.listPasskeys, registerPasskey: mocks.registerPasskey,
  removePasskey: mocks.removePasskey, renamePasskey: mocks.renamePasskey, reauthenticateWithPasskey: mocks.reauthenticateWithPasskey }));
vi.mock("./passkeys/webauthn", async original => ({ ...await original<typeof import("./passkeys/webauthn")>(), passkeysSupported: () => true }));
vi.mock("./reauthenticationApi", async original => ({ ...await original<typeof import("./reauthenticationApi")>(),
  reauthenticationStatus: mocks.reauthenticationStatus, verifyIdentity: mocks.verifyIdentity, requestEnrollmentEmail: mocks.requestEnrollmentEmail }));

import { requestReauthentication } from "../../lib/api/reauthentication";
import { StructuredApiError } from "../../lib/api/errors";
import { AccountRestorePhone } from "./AccountRestorePhone";
import { HostedIdpButtons, HostedLinkButtons } from "./HostedIdpButtons";
import type { HostedProvider } from "./hostedIdp";
import { PasskeyList } from "./passkeys/PasskeyList";
import { ReauthenticationDialog } from "./ReauthenticationDialog";
import type { SocialConfig } from "./socialSdk";

const mount = (node: ReactNode) => render(<QueryClientProvider client={new QueryClient({
  defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>{node}</QueryClientProvider>);

beforeEach(() => { Object.values(mocks).forEach(mock => mock.mockReset()); });

it("P6-F5 Change number clears the code, the new password and both requests", async () => {
  mocks.publicV1Request.mockResolvedValueOnce({ detail: "ok" })
    .mockRejectedValueOnce(new StructuredApiError(400, { detail: "Invalid or expired code." }))
    .mockResolvedValueOnce({ detail: "ok" });
  mount(<AccountRestorePhone footer={null} />);
  fireEvent.change(screen.getByLabelText("Phone number"), { target: { value: "+447700900123" } });
  fireEvent.click(screen.getByRole("button", { name: "Send code" }));
  fireEvent.change(await screen.findByLabelText("Six-digit code"), { target: { value: "123456" } });
  fireEvent.change(screen.getByLabelText("New password"), { target: { value: "a-long-new-password" } });
  fireEvent.click(screen.getByRole("button", { name: "Restore account" }));
  expect(await screen.findByText("Invalid or expired code.")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Change number" }));
  expect(screen.getByLabelText("Phone number")).toBeEnabled();
  expect(screen.queryByText("Invalid or expired code.")).toBeNull();
  expect(screen.queryByLabelText("Six-digit code")).toBeNull();
  fireEvent.change(screen.getByLabelText("Phone number"), { target: { value: "+447700900124" } });
  fireEvent.click(screen.getByRole("button", { name: "Send code" }));
  expect(await screen.findByLabelText("Six-digit code")).toHaveValue("");
  expect(screen.getByLabelText("New password")).toHaveValue("");
  expect(mocks.publicV1Request).toHaveBeenLastCalledWith(expect.stringContaining("/auth/phone/login/start"),
    expect.objectContaining({ body: expect.stringContaining("+447700900124") }));
});

function pageshow(persisted: boolean) {
  const event = new Event("pageshow");
  Object.defineProperty(event, "persisted", { value: persisted });
  act(() => { window.dispatchEvent(event); });
}

it("P6-F9 a pageshow restored from the back-forward cache re-enables the hosted provider buttons", async () => {
  mocks.beginSupabase.mockResolvedValue(undefined);
  mocks.finishFirebaseRedirect.mockResolvedValue(null);
  const provider: HostedProvider = { key: "oidc:acme", slug: "acme", kind: "supabase", displayName: "Acme", upstream: ["google"],
    projectUrl: "https://acme.supabase.example", firebase: { apiKey: "", authDomain: "", projectId: "" } };
  mount(<><HostedIdpButtons providers={[provider]} config={{} as SocialConfig} onResult={vi.fn()} onError={vi.fn()} />
    <HostedLinkButtons providers={[provider]} config={{} as SocialConfig} onLinked={vi.fn()} onError={vi.fn()} /></>);
  fireEvent.click(screen.getByRole("button", { name: "Continue with Acme" }));
  fireEvent.click(screen.getByRole("button", { name: "Link Acme" }));
  expect(await screen.findByRole("button", { name: "Connecting to Acme…" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Opening Acme…" })).toBeDisabled();
  pageshow(false);
  expect(screen.getByRole("button", { name: "Connecting to Acme…" })).toBeDisabled();
  pageshow(true);
  expect(screen.getByRole("button", { name: "Continue with Acme" })).toBeEnabled();
  expect(screen.getByRole("button", { name: "Link Acme" })).toBeEnabled();
});

it("P7-F5 asks to remove an unnamed passkey with its own translated sentence", async () => {
  mocks.listPasskeys.mockResolvedValue({ passkeys_allowed: true, passkeys: [{ id: 5, name: "", created_at: "2026-10-01T10:00:00Z",
    last_used_at: null, backed_up: false, usable_here: true, rp_id: "spaceworks.test" }] });
  mount(<PasskeyList onRecoveryCodes={vi.fn()} onSignedOut={vi.fn()} />);
  fireEvent.click(await screen.findByRole("button", { name: "Remove Passkey" }));
  expect(screen.getByRole("dialog")).toHaveAccessibleDescription(
    "This passkey will stop working, and your other devices will be signed out. Remove it from your device's password manager too.");
});

it("P7-F11 reopening the re-authentication dialog after a refusal shows no stale error", async () => {
  mocks.reauthenticationStatus.mockResolvedValue({ verified: false, password_available: true, mfa_enabled: false, providers: [], passkey_available: false });
  mocks.verifyIdentity.mockRejectedValue(new StructuredApiError(400, { detail: "Incorrect password." }));
  mount(<ReauthenticationDialog />);
  act(() => { void requestReauthentication(); });
  fireEvent.change(await screen.findByLabelText("Current password"), { target: { value: "wrong-password" } });
  fireEvent.click(screen.getByRole("button", { name: "Verify identity" }));
  expect(await screen.findByText("Incorrect password.")).toBeInTheDocument();
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cancel" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  act(() => { void requestReauthentication(); });
  expect(await screen.findByLabelText("Current password")).toHaveValue("");
  expect(screen.queryByText("Incorrect password.")).toBeNull();
});
