import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { apiError } from "../../../lib/api/errors";
import { PhoneSignInStep } from "../PhoneSignInStep";

const { publicV1Request } = vi.hoisted(() => ({ publicV1Request: vi.fn() }));
vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), publicV1Request }));
vi.mock("../useResendCooldown", () => ({ useResendCooldown: () => ({ left: 0, restart: vi.fn() }) }));
vi.mock("../../../components/auth/TurnstileWidget", () => ({
  TurnstileWidget: ({ onToken }: { onToken: (token: string) => void }) =>
    <button type="button" onClick={() => onToken("fake-captcha-token")}>Complete the check</button>,
}));
const phone = "+447700900123";
const code = "123456";
function mount() {
  const signedIn = vi.fn();
  render(<QueryClientProvider client={new QueryClient()}><PhoneSignInStep embedded onSignedIn={signedIn}
    onMfaChallenge={vi.fn()} onBack={vi.fn()} turnstileSiteKey="fake-site-key" /></QueryClientProvider>);
  fireEvent.change(screen.getByLabelText("Phone number"), { target: { value: phone } });
  fireEvent.click(screen.getByRole("button", { name: "Send code" }));
  return signedIn;
}
async function confirmCode() {
  fireEvent.change(await screen.findByLabelText("Sign-in code"), { target: { value: code } });
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
}
beforeEach(() => publicV1Request.mockReset());

it("binds an invalid or expired code to the field and keeps the person signed out", async () => {
  const detail = "Invalid or expired verification code.";
  publicV1Request.mockResolvedValueOnce({ detail: "If that number is registered, a code is on its way." })
    .mockRejectedValueOnce(apiError(400, { code: "invalid", detail: [detail] }));
  const signedIn = mount();
  await confirmCode();
  expect((await screen.findByRole("alert")).textContent).toBe(detail);
  expect(screen.getByLabelText("Sign-in code")).toHaveAccessibleDescription(detail);
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(signedIn).not.toHaveBeenCalled();
});

it("posts the anonymous confirmation once while the request is pending", async () => {
  let resolve!: (result: object) => void;
  publicV1Request.mockResolvedValueOnce({ detail: "If that number is registered, a code is on its way." })
    .mockReturnValueOnce(new Promise<object>(done => { resolve = done; }));
  const signedIn = mount();
  await confirmCode();
  const pending = await screen.findByRole("button", { name: "Please wait…" });
  expect(pending).toBeDisabled();
  fireEvent.click(pending);
  const session = { access: "fake-session", surface: "member" };
  resolve(session);
  await waitFor(() => expect(signedIn).toHaveBeenCalledExactlyOnceWith(session));
  expect(publicV1Request.mock.calls).toEqual([
    ["/auth/phone/login/start", { method: "POST", credentials: "include", headers: { Authorization: "" }, body: JSON.stringify({ phone }) }],
    ["/auth/phone/login/confirm", { method: "POST", credentials: "include", headers: { Authorization: "" }, body: JSON.stringify({ phone, code }) }],
  ]);
});

it("shows the specific unconfigured phone surface response", async () => {
  const detail = "Phone sign-in is not available on this deployment.";
  publicV1Request.mockRejectedValueOnce(apiError(404, { detail }));
  mount();
  expect((await screen.findByRole("alert")).textContent).toBe(detail);
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});

it("shows the retry-after wait when phone sign-in is throttled", async () => {
  publicV1Request.mockRejectedValueOnce(apiError(429, { code: "ip_blocked" }, new Headers({ "Retry-After": "120" })));
  mount();
  expect((await screen.findByRole("alert")).textContent).toBe("Too many failed sign-ins from your network. Try again in about 2 minutes.");
});

it("resends with the CAPTCHA token even when the previous code is filled in", async () => {
  const ack = { detail: "If that number is registered, a code is on its way." };
  publicV1Request.mockResolvedValueOnce(ack).mockRejectedValueOnce(apiError(400, {
    code: "captcha_required", turnstile_site_key: "fake-site-key", turnstile_action: "code",
  })).mockResolvedValueOnce(ack);
  const signedIn = mount();
  fireEvent.change(await screen.findByLabelText("Sign-in code"), { target: { value: code } });
  fireEvent.click(screen.getByRole("button", { name: "Send a new code" }));
  fireEvent.click(await screen.findByRole("button", { name: "Complete the check" }));
  await waitFor(() => expect(publicV1Request).toHaveBeenCalledTimes(3));
  const [initial, resend, checked] = publicV1Request.mock.calls;
  const options = { method: "POST", credentials: "include", headers: { Authorization: "" }, body: JSON.stringify({ phone }) };
  expect(initial).toEqual(["/auth/phone/login/start", options]);
  expect(resend).toEqual(initial);
  expect(checked).toEqual(["/auth/phone/login/start", {
    ...options, headers: { Authorization: "", "X-Turnstile-Token": "fake-captcha-token" },
  }]);
  expect(signedIn).not.toHaveBeenCalled();
});

it("associates the number validation failure with the phone field", async () => {
  const detail = "Ensure this field has no more than 32 characters.";
  publicV1Request.mockRejectedValueOnce(apiError(400, { phone: [detail] }));
  mount();
  expect(await screen.findByText(detail)).toBeVisible();
  expect(screen.getByLabelText("Phone number")).toHaveAccessibleDescription(detail);
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});
