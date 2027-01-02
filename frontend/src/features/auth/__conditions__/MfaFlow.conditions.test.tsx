import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { API_V1_URL } from "../../../lib/api";
import { MfaFlow } from "../MfaFlow";
import type { MfaChallenge } from "../mfaApi";

vi.mock("../../../lib/api/authFreeze", () => ({ freezeBeforeAuthMutation: vi.fn() }));
vi.mock("../passkeys/webauthn", async original => ({
  ...await original<typeof import("../passkeys/webauthn")>(),
  passkeysSupported: () => true,
  getPasskeyAssertion: vi.fn().mockResolvedValue({ id: "fake-passkey-credential" }),
}));
const challenge: MfaChallenge = { mfa_required: true, challenge: "fake-challenge", expires_in: 600, enrollment_required: false, factors: ["totp", "recovery"] };
function mount(fetcher: ReturnType<typeof vi.fn>, values: Partial<MfaChallenge> = {}) {
  vi.stubGlobal("fetch", fetcher);
  const onComplete = vi.fn();
  const onCancel = vi.fn();
  render(<QueryClientProvider client={new QueryClient()}><MfaFlow challenge={{ ...challenge, ...values }} embedded onComplete={onComplete} onCancel={onCancel} /></QueryClientProvider>);
  return { onComplete, onCancel };
}
function verify(label: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value: "123456" } });
  fireEvent.click(screen.getByRole("button", { name: "Verify" }));
}
const expected = (path: string, body: object) => [API_V1_URL + path, {
  method: "POST", credentials: "include", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
}];
afterEach(() => vi.unstubAllGlobals());

it("keeps the factor fixed until a single verification finishes", async () => {
  let finish!: (result: Response) => void;
  const fetcher = vi.fn(() => new Promise<Response>(resolve => { finish = resolve; }));
  const { onComplete } = mount(fetcher);
  verify("Authenticator code");
  await waitFor(() => expect(fetcher.mock.calls).toEqual([
    expected("/auth/mfa/verify", { challenge: challenge.challenge, code: "123456", factor: "totp" }),
  ]));
  const field = screen.getByLabelText("Authenticator code");
  expect(field).toBeDisabled();
  expect(screen.getByRole("button", { name: "Use a recovery code instead" })).toBeDisabled();
  fireEvent.submit(field.closest("form")!);
  expect(fetcher).toHaveBeenCalledOnce();
  const result = { access: "fake-session" };
  finish(Response.json(result));
  await waitFor(() => expect(onComplete).toHaveBeenCalledExactlyOnceWith(result));
});

it("describes a wrong or expired emailed code on the field", async () => {
  const fetcher = vi.fn().mockResolvedValue(Response.json({ code: "login_code_invalid", detail: ["That code is not right or has expired."] }, { status: 400 }));
  const { onComplete } = mount(fetcher, { purpose: "risk", factors: ["email_code"] });
  verify("Emailed code");
  const detail = "That code didn't match or has expired. Check the latest email, or send a new code.";
  expect((await screen.findByRole("alert")).textContent).toBe(detail);
  expect(screen.getByLabelText("Emailed code")).toHaveAccessibleDescription(detail);
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(onComplete).not.toHaveBeenCalled();
});

it("lets the person restart when the MFA challenge expires", async () => {
  const detail = "Invalid or expired MFA challenge.";
  const fetcher = vi.fn().mockResolvedValue(Response.json({ code: "authentication_failed", detail }, { status: 401 }));
  const { onCancel, onComplete } = mount(fetcher);
  verify("Authenticator code");
  expect((await screen.findByRole("alert")).textContent).toBe(detail);
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Back to sign-in" }));
  expect(onCancel).toHaveBeenCalledOnce();
  expect(onComplete).not.toHaveBeenCalled();
});

it("does not show an enrollment key if the authenticator is already enrolled", async () => {
  const detail = "MFA is already enrolled.";
  const fetcher = vi.fn().mockResolvedValue(Response.json({ code: "authentication_failed", detail }, { status: 401 }));
  const { onComplete } = mount(fetcher, { enrollment_required: true });
  fireEvent.click(screen.getByRole("button", { name: "Show enrollment QR and key" }));
  expect((await screen.findByRole("alert")).textContent).toBe(detail);
  expect(fetcher.mock.calls).toEqual([expected("/auth/mfa/enroll", { challenge: challenge.challenge })]);
  expect(screen.queryByRole("img")).toBeNull();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(onComplete).not.toHaveBeenCalled();
});

it("keeps the code after a challenge throttle and displays the wait", async () => {
  const detail = "Request was throttled. Expected available in 60 seconds.";
  const fetcher = vi.fn().mockResolvedValue(Response.json({ code: "throttled", detail }, {
    status: 429, headers: { "Retry-After": "60" },
  }));
  const { onComplete } = mount(fetcher);
  verify("Authenticator code");
  expect((await screen.findByRole("alert")).textContent).toBe(detail);
  expect(screen.getByLabelText("Authenticator code")).toHaveValue("123456");
  expect(screen.getByRole("button", { name: "Verify" })).toBeEnabled();
  expect(screen.getByRole("button", { name: "Verify" })).not.toHaveAttribute("aria-disabled");
  expect(onComplete).not.toHaveBeenCalled();
});

it("posts passkey options and verification for the same sign-in challenge", async () => {
  const ceremony = "fake-ceremony";
  const session = { access: "fake-member-session" };
  const fetcher = vi.fn().mockResolvedValueOnce(Response.json({ ceremony, options: {} })).mockResolvedValueOnce(Response.json(session));
  const { onComplete } = mount(fetcher, { factors: ["passkey", "totp"] });
  fireEvent.click(screen.getByRole("button", { name: "Use your passkey" }));
  await waitFor(() => expect(onComplete).toHaveBeenCalledExactlyOnceWith(session));
  expect(fetcher.mock.calls).toEqual([
    expected("/auth/mfa/passkey/options", { challenge: challenge.challenge }),
    expected("/auth/mfa/verify", {
      challenge: challenge.challenge, factor: "passkey", webauthn: { ceremony, credential: { id: "fake-passkey-credential" } },
    }),
  ]);
});
