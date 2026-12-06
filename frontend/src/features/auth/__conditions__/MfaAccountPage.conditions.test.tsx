import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { apiError } from "../../../lib/api/errors";
import { MfaAccountPage } from "../MfaAccountPage";

const { request, clear, refresh } = vi.hoisted(() => ({ request: vi.fn(), clear: vi.fn(), refresh: vi.fn() }));
vi.mock("../../../lib/api", async original => ({
  ...await original<typeof import("../../../lib/api")>(), staffRequest: request, clearAccessToken: clear,
  refreshAccessToken: refresh, getAccessToken: () => null,
}));
vi.mock("../../../lib/api/sessionContext", async original => ({
  ...await original<typeof import("../../../lib/api/sessionContext")>(), currentSessionContext: () => "person",
}));
vi.mock("../KnownDevicesList", () => ({ KnownDevicesList: () => null }));
vi.mock("../LinkedSignInList", () => ({ LinkedSignInList: () => null }));
vi.mock("../passkeys/PasskeyList", () => ({ PasskeyList: () => null }));
const password = "fake-current-password";
const status = { available: true, enabled: false, required: false, password_available: true };
const changes = () => request.mock.calls.filter(([, options]) => options?.method === "POST");
function mount() {
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><MfaAccountPage /></MemoryRouter></QueryClientProvider>);
}
beforeEach(() => { request.mockReset(); clear.mockReset(); refresh.mockReset().mockResolvedValue(true); });
afterEach(() => window.history.replaceState({}, "", "/"));

it("starts enrollment once with the current password and passes the server challenge to MFA", async () => {
  let finish!: (value: object) => void;
  request.mockImplementation((path: string, options?: RequestInit) => {
    if (options?.method === "POST") return new Promise<object>(resolve => { finish = resolve; });
    return Promise.resolve(path === "/auth/mfa" ? status : { passkeys: [], passkeys_allowed: true });
  });
  window.history.replaceState({}, "", "/mfa?return=%2Fm%2Flab%2Fadmin");
  mount();
  fireEvent.change(await screen.findByLabelText("Confirm your current password"), { target: { value: password } });
  expect(screen.getByRole("link", { name: "Back to where you were" })).toHaveAttribute("href", "/m/lab/admin");
  fireEvent.click(screen.getByRole("button", { name: "Enroll authenticator" }));
  const pending = await screen.findByRole("button", { name: /Working/ });
  expect(pending).toBeDisabled();
  fireEvent.click(pending);
  expect(changes()).toEqual([["/auth/mfa", { method: "POST", body: JSON.stringify({ password }) }]]);
  finish({ mfa_required: true, challenge: "fake-enrollment-challenge", expires_in: 300, enrollment_required: true });
  expect(await screen.findByRole("button", { name: "Show enrollment QR and key" })).toBeVisible();
  expect(clear).toHaveBeenCalledOnce();
});

it("requires confirmation to disable and keeps the enrolled factor when the server refuses", async () => {
  const detail = "Staff need a second factor. Add a passkey before removing the authenticator.";
  request.mockImplementation((path: string, options?: RequestInit) => {
    // The server can require MFA after the settings page loaded.
    if (options?.method === "POST") return Promise.reject(apiError(403, { code: "last_factor", detail }));
    return Promise.resolve(path === "/auth/mfa" ? { ...status, enabled: true } : { passkeys: [], passkeys_allowed: true });
  });
  mount();
  fireEvent.change(await screen.findByLabelText("Confirm your current password"), { target: { value: password } });
  fireEvent.click(screen.getByRole("button", { name: "Disable MFA…" }));
  const dialog = screen.getByRole("dialog", { name: "Disable MFA?" });
  expect(dialog).toHaveAccessibleDescription("Your account will no longer require an authenticator.");
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(changes()).toEqual([]);
  fireEvent.click(screen.getByRole("button", { name: "Disable MFA…" }));
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Disable MFA" }));
  expect((await screen.findByRole("alert")).textContent).toBe(detail);
  expect(screen.getByText("Authenticator on")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(changes()).toEqual([["/auth/mfa/disable", { method: "POST", body: JSON.stringify({ password }) }]]);
  expect(clear).not.toHaveBeenCalled();
});

it("gives an expired session a sign-in link and no settings Retry", async () => {
  const detail = "Authentication credentials were not provided.";
  request.mockImplementation((path: string) => path === "/auth/mfa"
    ? Promise.reject(apiError(401, { code: "not_authenticated", detail }))
    : Promise.resolve({ passkeys: [], passkeys_allowed: true }));
  mount();
  expect(await screen.findByText(detail)).toBeVisible();
  await waitFor(() => expect(screen.getByRole("link", { name: "Sign in" })).toHaveAttribute("href", "/member"));
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});

it("offers Retry on an authenticator settings outage and returns to the loaded controls", async () => {
  let requests = 0;
  request.mockImplementation((path: string) => {
    if (path !== "/auth/mfa") return Promise.resolve({ passkeys: [], passkeys_allowed: true });
    requests += 1;
    return requests === 1 ? Promise.reject(apiError(503, { detail: "Account security is temporarily unavailable." })) : Promise.resolve(status);
  });
  mount();
  expect(await screen.findByText("Couldn't load authenticator settings. Try again.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByRole("button", { name: "Enroll authenticator" })).toBeVisible();
  expect(requests).toBe(2);
});

it("ends the current session after a confirmed authenticator disable", async () => {
  request.mockImplementation((path: string, options?: RequestInit) => Promise.resolve(options?.method === "POST"
    ? { available: true, enabled: false, required: false }
    : path === "/auth/mfa" ? { ...status, enabled: true } : { passkeys: [], passkeys_allowed: true }));
  mount();
  fireEvent.change(await screen.findByLabelText("Confirm your current password"), { target: { value: password } });
  fireEvent.click(screen.getByRole("button", { name: "Disable MFA…" }));
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Disable MFA" }));
  expect(await screen.findByText("Your previous sessions have ended. Sign in again to continue.")).toBeVisible();
  expect(changes()).toEqual([["/auth/mfa/disable", { method: "POST", body: JSON.stringify({ password }) }]]);
  expect(clear).toHaveBeenCalledOnce();
});

it("keeps the authenticator settings open on a wrong password", async () => {
  const detail = "Password verification failed.";
  request.mockImplementation((path: string, options?: RequestInit) => options
    ? Promise.reject(apiError(401, { code: "authentication_failed", detail }))
    : Promise.resolve(path === "/auth/mfa" ? status : { passkeys: [], passkeys_allowed: true }));
  mount();
  const field = await screen.findByLabelText("Confirm your current password");
  fireEvent.change(field, { target: { value: password } });
  fireEvent.click(screen.getByRole("button", { name: "Enroll authenticator" }));
  expect((await screen.findByRole("alert")).textContent).toBe(detail);
  expect(screen.getByLabelText("Confirm your current password")).toHaveValue(password);
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(clear).not.toHaveBeenCalled();
});
