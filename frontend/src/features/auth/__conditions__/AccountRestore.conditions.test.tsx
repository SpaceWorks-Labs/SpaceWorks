import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { apiError } from "../../../lib/api/errors";
import { AccountRestorePage } from "../AccountRestorePage";
import { AccountRestorePhone } from "../AccountRestorePhone";
import { AccountRestoreSocial } from "../AccountRestoreSocial";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async original => ({
  ...await original<typeof import("../../../lib/api")>(), publicV1Request: request,
}));
const restored = "Your account is restored. Sign in again. Memberships remain revoked.";
const proofError = "Invalid or expired restore proof.";
const phone = "+447700900123";
const password = "fake-new-password";
const email = "member@example.invalid";
const token = "fake-restore-token";
const post = (body: object) => ({ method: "POST", headers: { Authorization: "" }, body: JSON.stringify(body) });

function show(node: ReactNode) {
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter>{node}</MemoryRouter></QueryClientProvider>);
}
function fill(label: string, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
}
function press(name: string) {
  fireEvent.click(screen.getByRole("button", { name }));
}
beforeEach(() => { request.mockReset(); });
afterEach(() => {
  window.history.replaceState({}, "", "/");
  sessionStorage.removeItem("spaceworks.restore.social.nonce");
});

it("posts the email restore proof once and returns to sign-in", async () => {
  window.history.replaceState({}, "", `/account/restore#email=${email}&token=${token}`);
  let finish!: (result: object) => void;
  request.mockReturnValue(new Promise<object>(resolve => { finish = resolve; }));
  show(<AccountRestorePage />);
  expect(window.location.hash).toBe("");
  fill("New password", password);
  press("Restore account");
  await waitFor(() => expect(request.mock.calls).toEqual([["/auth/account/restore/email", post({ email, token, new_password: password })]]));
  const submit = screen.getByRole("button", { name: /please wait|working|restore account/i });
  expect(submit).toBeDisabled();
  fireEvent.click(submit);
  expect(request).toHaveBeenCalledOnce();
  finish({ restored: true, detail: restored });
  expect(await screen.findByText(restored)).toBeVisible();
  expect(screen.getByRole("link", { name: "Return to sign-in" })).toHaveAttribute("href", "/member");
});

it("requires the complete email link before sending anything", () => {
  show(<AccountRestorePage />);
  expect(screen.getByRole("button", { name: "Restore account" })).toHaveAttribute("aria-disabled", "true");
  expect(request).not.toHaveBeenCalled();
});

it("keeps an expired email proof out of sign-in", async () => {
  window.history.replaceState({}, "", `/account/restore#email=${email}&token=${token}`);
  request.mockRejectedValueOnce(apiError(400, { code: "invalid", detail: [proofError] }));
  show(<AccountRestorePage />);
  fill("New password", password);
  press("Restore account");
  expect((await screen.findByRole("alert")).textContent).toBe(proofError);
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(window.location.pathname).toBe("/account/restore");
});

async function phoneProof() {
  request.mockResolvedValueOnce({ detail: "If that number is registered, a code is on its way." });
  show(<AccountRestorePhone footer={null} />);
  fill("Phone number", phone);
  press("Send code");
  await screen.findByLabelText("Six-digit code");
  fill("Six-digit code", "123456");
  fill("New password", password);
}

it("uses the generic text step before posting the phone restore and new password", async () => {
  await phoneProof();
  request.mockResolvedValueOnce({ restored: true, detail: restored });
  expect(screen.getByRole("button", { name: /Send a new code in/ })).toBeDisabled();
  press("Restore account");
  expect(await screen.findByText(restored)).toBeVisible();
  expect(request.mock.calls).toEqual([
    ["/auth/phone/login/start", { ...post({ phone }), credentials: "include" }],
    ["/auth/account/restore/phone", post({ phone, code: "123456", new_password: password })],
  ]);
});

it("associates an invalid phone restore proof with the entered code", async () => {
  await phoneProof();
  request.mockRejectedValueOnce(apiError(400, { code: "invalid", detail: [proofError] }));
  press("Restore account");
  expect((await screen.findByRole("alert")).textContent).toBe(proofError);
  expect(screen.getByLabelText("Six-digit code")).toHaveAccessibleDescription(proofError);
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});

it("posts a provider return once and clears the stored nonce", async () => {
  sessionStorage.setItem("spaceworks.restore.social.nonce", "fake-nonce");
  request.mockImplementation((path: string) => Promise.resolve(path === "/config" ? {} : { restored: true, detail: restored }));
  show(<AccountRestoreSocial footer={null} returned={{ state: "fake-state", code: "fake-provider-code", idToken: "" }} />);
  expect(await screen.findByText(restored)).toBeVisible();
  expect(request.mock.calls.filter(([path]) => path !== "/config")).toEqual([
    ["/auth/account/restore/social/complete", post({ state: "fake-state", nonce: "fake-nonce", code: "fake-provider-code" })],
  ]);
  expect(sessionStorage.getItem("spaceworks.restore.social.nonce")).toBeNull();
});

it("drops a refused provider return so the person can start a fresh proof", async () => {
  const config = { social_auth: { google: { enabled: true } } };
  sessionStorage.setItem("spaceworks.restore.social.nonce", "fake-nonce");
  request.mockImplementation((path: string) => path === "/config" ? Promise.resolve(config) : Promise.reject(
    apiError(401, { code: "authentication_failed", detail: proofError }),
  ));
  show(<AccountRestoreSocial footer={null} returned={{ state: "fake-state", code: "fake-provider-code", idToken: "" }} />);
  expect((await screen.findByRole("alert")).textContent).toBe(proofError);
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(sessionStorage.getItem("spaceworks.restore.social.nonce")).toBeNull();
  press("Start again");
  expect(await screen.findByLabelText("Username")).toBeVisible();
  expect(screen.queryByRole("alert")).toBeNull();
  expect(request.mock.calls.filter(([path]) => path !== "/config")).toEqual([
    ["/auth/account/restore/social/complete", post({ state: "fake-state", nonce: "fake-nonce", code: "fake-provider-code" })],
  ]);
});

it("places the password validator refusal on the new password field", async () => {
  const detail = "This password is too common.";
  window.history.replaceState({}, "", `/account/restore#email=${email}&token=${token}`);
  request.mockRejectedValueOnce(apiError(400, { new_password: [detail] }));
  show(<AccountRestorePage />);
  fill("New password", password);
  press("Restore account");
  expect(await screen.findByText(detail)).toBeVisible();
  expect(screen.getByLabelText("New password")).toHaveAccessibleDescription(detail);
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});

it("recovers configuration after an outage and sends the exact provider start request once", async () => {
  const config = { social_auth: { google: { enabled: true } } };
  const providerUrl = "https://idp.example.invalid/authorize";
  const origin = window.location.origin;
  const assign = vi.fn();
  vi.stubGlobal("location", { ...window.location, origin, assign });
  let finish!: (value: object) => void;
  request.mockRejectedValueOnce(apiError(503, { detail: "Provider configuration is unavailable." }))
    .mockResolvedValueOnce(config).mockReturnValueOnce(new Promise<object>(resolve => { finish = resolve; }));
  try {
    show(<AccountRestoreSocial footer={null} returned={{ state: "", code: "", idToken: "" }} />);
    const alert = within(await screen.findByRole("alert"));
    expect(alert.getByText("Provider configuration is unavailable.")).toBeVisible();
    fireEvent.click(alert.getByRole("button", { name: "Retry" }));
    await screen.findByRole("option", { name: "Google" });
    fill("Username", "maker");
    press("Continue to provider");
    const pending = await screen.findByRole("button", { name: /Please wait/ });
    expect(pending).toBeDisabled();
    fireEvent.click(pending);
    expect(request.mock.calls).toEqual([["/config"], ["/config"], [
      "/auth/account/restore/social/start", post({ username: "maker", provider: "google", redirect_uri: origin + "/account/restore" }),
    ]]);
    finish({ authorization_url: providerUrl, state: "fake-state", nonce: "fake-nonce", expires_in: 300 });
    await waitFor(() => expect(assign).toHaveBeenCalledExactlyOnceWith(providerUrl));
    expect(sessionStorage.getItem("spaceworks.restore.social.nonce")).toBe("fake-nonce");
  } finally { vi.unstubAllGlobals(); }
});

it("waits for a network block on the phone restore flow and retains the pending form", async () => {
  await phoneProof();
  request.mockRejectedValueOnce(apiError(429, { code: "ip_blocked" }, new Headers({ "Retry-After": "120" })));
  press("Restore account");
  expect((await screen.findByRole("alert")).textContent).toBe("Too many failed sign-ins from your network. Try again in about 2 minutes.");
  expect(screen.getByLabelText("Six-digit code")).toHaveValue("123456");
  expect(screen.getByLabelText("New password")).toHaveValue(password);
});

it("explains a deployment with phone sign-in unavailable before showing the restore code field", async () => {
  const detail = "Phone sign-in is not available on this deployment.";
  request.mockRejectedValueOnce(apiError(404, { detail }));
  show(<AccountRestorePhone footer={null} />);
  fill("Phone number", phone);
  press("Send code");
  expect((await screen.findByRole("alert")).textContent).toBe(detail);
  expect(screen.queryByLabelText("Six-digit code")).toBeNull();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});
