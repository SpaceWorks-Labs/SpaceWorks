import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { apiError } from "../../../lib/api/errors";
import { requestReauthentication } from "../../../lib/api/reauthentication";
import { PasswordlessMfaProof } from "../PasswordlessMfaProof";
import { ReauthenticationDialog } from "../ReauthenticationDialog";
import { ReauthenticationReturn } from "../ReauthenticationReturn";

const { request, refresh, social } = vi.hoisted(() => ({ request: vi.fn(), refresh: vi.fn(), social: vi.fn() }));
vi.mock("../../../lib/api", async original => ({
  ...await original<typeof import("../../../lib/api")>(), staffRequest: request,
  getAccessToken: () => null, refreshAccessToken: refresh,
}));
vi.mock("../reauthenticationSocial", () => ({ reauthenticateSocial: social }));
const passwordStatus = { verified: false, password_available: true, mfa_enabled: true, providers: [], passkey_available: false };
const passwordless = { ...passwordStatus, password_available: false, mfa_enabled: false, providers: ["oidc:makers"] };
const token = "fake-confirmation-token";
const post = (body: object) => ({ method: "POST", body: JSON.stringify(body) });

function mount(node: ReactNode) {
  const client = new QueryClient();
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}><MemoryRouter>{node}</MemoryRouter></QueryClientProvider>);
  return invalidate;
}
function click(name: string | RegExp) {
  fireEvent.click(screen.getByRole("button", { name }));
}
async function openDialog() {
  const invalidate = mount(<ReauthenticationDialog />);
  let result!: Promise<boolean>;
  act(() => { result = requestReauthentication(); });
  await screen.findByRole("dialog");
  return { result, invalidate };
}
function emailReturn(withToken = true) {
  window.history.replaceState({}, "", `/reauth/enrollment/confirm${withToken ? "#token=" + token : ""}`);
  return mount(<ReauthenticationReturn confirmation />);
}
beforeEach(() => { request.mockReset(); social.mockReset(); refresh.mockReset().mockResolvedValue(true); });
afterEach(() => { window.history.replaceState({}, "", "/"); vi.restoreAllMocks(); });

it("verifies the current session once before releasing the paused action", async () => {
  let complete!: (value: object) => void;
  request.mockResolvedValueOnce(passwordStatus).mockReturnValueOnce(new Promise<object>(resolve => { complete = resolve; }));
  const { result, invalidate } = await openDialog();
  fireEvent.change(await screen.findByLabelText("Current password"), { target: { value: "fake-current-password" } });
  fireEvent.change(screen.getByLabelText("Authenticator code"), { target: { value: "123456" } });
  click("Verify identity");
  const pending = await screen.findByRole("button", { name: "Verifying…" });
  expect(pending).toBeDisabled();
  fireEvent.submit(pending.closest("form")!);
  expect(request.mock.calls).toEqual([
    ["/auth/reauth"], ["/auth/reauth", post({ password: "fake-current-password", code: "123456" })],
  ]);
  complete({ verified: true, expires_in: 600 });
  await expect(result).resolves.toBe(true);
  expect(invalidate).toHaveBeenCalledTimes(2);
  expect(invalidate).toHaveBeenLastCalledWith({ queryKey: ["reauthentication-status"] });
});

it("keeps the paused action blocked on a rejected factor and resolves false on Cancel", async () => {
  const detail = "Identity verification failed.";
  request.mockResolvedValueOnce(passwordStatus).mockRejectedValueOnce(apiError(401, { code: "authentication_failed", detail }));
  const { result } = await openDialog();
  await screen.findByLabelText("Authenticator code");
  click("Verify identity");
  expect((await screen.findByRole("alert")).textContent).toBe(detail);
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  click("Cancel");
  await expect(result).resolves.toBe(false);
  expect(request.mock.calls).toHaveLength(2);
});

it("sends passwordless enrollment email without marking the session verified", async () => {
  request.mockResolvedValueOnce(passwordless).mockResolvedValueOnce({ sent: true });
  const invalidate = mount(<PasswordlessMfaProof />);
  fireEvent.click(await screen.findByRole("button", { name: "Email enrollment confirmation" }));
  expect(await screen.findByText("Open the confirmation link in this browser, then return here to enroll.")).toBeVisible();
  expect(request.mock.calls).toEqual([["/auth/reauth"], ["/auth/reauth/enrollment/email", post({})]]);
  expect(invalidate).not.toHaveBeenCalled();
});

it("waits for a complete passwordless provider proof before claiming success", async () => {
  let complete!: () => void;
  request.mockResolvedValueOnce({ ...passwordless, mfa_enabled: true });
  social.mockReturnValueOnce(new Promise(resolve => {
    complete = () => resolve({ verified: false, mfa_required: true, factor_required: "totp", factor_token: "fake-factor-token", expires_in: 300 });
  }));
  mount(<PasswordlessMfaProof />);
  const verify = await screen.findByRole("button", { name: "Verify with oidc:makers" });
  fireEvent.click(verify);
  await waitFor(() => expect(verify).toBeDisabled());
  expect(social).toHaveBeenCalledExactlyOnceWith("oidc:makers", { client: expect.any(QueryClient), meta: undefined, mutationKey: undefined });
  complete();
  await waitFor(() => expect(verify).toBeEnabled());
  expect(screen.queryByText("Identity verified. You can enroll an authenticator now.")).toBeNull();
});

it("keeps the passwordless email refusal visible with no Retry", async () => {
  const detail = "A verified email address on a passwordless account is required.";
  request.mockResolvedValueOnce(passwordless).mockRejectedValueOnce(apiError(403, { code: "permission_denied", detail }));
  mount(<PasswordlessMfaProof />);
  fireEvent.click(await screen.findByRole("button", { name: "Email enrollment confirmation" }));
  expect((await screen.findByRole("alert")).textContent).toBe(detail);
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});

it("clears the email token from the address and returns to MFA after confirmation", async () => {
  request.mockResolvedValueOnce({ confirmed: true });
  emailReturn();
  expect(window.location.hash).toBe("");
  click("Confirm enrollment");
  expect(await screen.findByRole("link", { name: "Enroll authenticator" })).toHaveAttribute("href", "/mfa");
  expect(refresh).toHaveBeenCalledOnce();
  expect(request.mock.calls).toEqual([["/auth/reauth/enrollment/confirm", post({ token })]]);
});

it("does not submit an incomplete confirmation link", () => {
  emailReturn(false);
  expect(screen.getByRole("button", { name: "Confirm enrollment" })).toHaveAttribute("aria-disabled", "true");
  expect(refresh).not.toHaveBeenCalled();
  expect(request).not.toHaveBeenCalled();
});

it("requires the original signed-in browser for the email return", async () => {
  refresh.mockResolvedValueOnce(false);
  emailReturn();
  click("Confirm enrollment");
  expect((await screen.findByRole("alert")).textContent).toBe("Open this link in the same signed-in browser session that requested it.");
  expect(request).not.toHaveBeenCalled();
  expect(screen.queryByRole("link", { name: "Enroll authenticator" })).toBeNull();
});

it("shows an expired enrollment intent without opening the enrollment route", async () => {
  const detail = "Invalid or expired verification intent.";
  request.mockRejectedValueOnce(apiError(401, { code: "authentication_failed", detail }));
  emailReturn();
  click("Confirm enrollment");
  expect((await screen.findByRole("alert")).textContent).toBe(detail);
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(screen.queryByRole("link", { name: "Enroll authenticator" })).toBeNull();
});

it("closes the provider popup without posting an email confirmation", () => {
  const close = vi.spyOn(window, "close").mockImplementation(() => {});
  mount(<ReauthenticationReturn confirmation={false} />);
  click("Close this window");
  expect(close).toHaveBeenCalledOnce();
  expect(request).not.toHaveBeenCalled();
});

it("exposes a Retry action for the verification options when the network fails", async () => {
  const detail = "We couldn't reach the server. Check your connection, then try again.";
  request.mockRejectedValueOnce(new Error(detail)).mockResolvedValueOnce(passwordStatus);
  const { result } = await openDialog();
  const alert = within(await screen.findByRole("alert"));
  expect(alert.getByText(detail)).toBeVisible();
  fireEvent.click(alert.getByRole("button", { name: "Retry" }));
  expect(await screen.findByLabelText("Current password")).toBeVisible();
  expect(request.mock.calls).toEqual([["/auth/reauth"], ["/auth/reauth"]]);
  click("Cancel");
  await expect(result).resolves.toBe(false);
});

it("sends one confirmation post while returning to enrollment is pending", async () => {
  let complete!: (value: object) => void;
  request.mockReturnValueOnce(new Promise<object>(resolve => { complete = resolve; }));
  emailReturn();
  click("Confirm enrollment");
  const pending = await screen.findByRole("button", { name: "Confirming..." });
  expect(pending).toBeDisabled();
  fireEvent.click(pending);
  await waitFor(() => expect(request.mock.calls).toEqual([["/auth/reauth/enrollment/confirm", post({ token })]]));
  complete({ confirmed: true });
  expect(await screen.findByRole("link", { name: "Enroll authenticator" })).toHaveAttribute("href", "/mfa");
});
