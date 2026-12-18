import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api/errors";
import { confirmationFailure } from "./passwordRecovery";
import { loadScript } from "./socialSdk";
import { PasswordStrength } from "./PasswordStrength";
import { PasswordInput } from "./PasswordInput";
import { SocialSignInButtons } from "./SocialSignInButtons";
import { MfaFlow } from "./MfaFlow";
import type { MfaChallenge } from "./mfaApi";

const auth = vi.hoisted(() => ({ config: vi.fn(), complete: vi.fn(), resend: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), publicV1Request: auth.config }));
vi.mock("./socialSdk", async original => ({ ...await original<typeof import("./socialSdk")>(), completeOidcBrowserCallback: auth.complete }));
vi.mock("./mfaApi", async original => ({ ...await original<typeof import("./mfaApi")>(), resendLoginCode: auth.resend }));
vi.mock("../../components/auth/TurnstileWidget", () => ({ TurnstileWidget: ({ siteKey }: { siteKey: string }) => <div role="group" aria-label={siteKey} /> }));

it("retries loading a provider script after a failed request", async () => {
  const url = new URL("/idp-test.js", window.location.origin).href;
  const first = loadScript(url);
  const failed = Array.from(document.scripts).find(script => script.src === url)!;
  failed.dispatchEvent(new Event("error"));
  await expect(first).rejects.toThrow("Unable to load the identity provider.");
  expect(failed.isConnected).toBe(false);
  const next = loadScript(url);
  const retry = Array.from(document.scripts).find(script => script.src === url)!;
  expect(retry).not.toBe(failed);
  retry.dispatchEvent(new Event("load"));
  await expect(next).resolves.toBeUndefined();
  retry.remove();
});

it("distinguishes invalid reset proofs from throttling and transport failures", () => {
  const expired = new StructuredApiError(400, { code: "invalid", detail: ["Invalid or expired verification code."] });
  const limited = new StructuredApiError(429, { code: "throttled" }, new Headers({ "Retry-After": "30" }));
  const unavailable = new StructuredApiError(503, { code: "service_unavailable" });
  expect(expired).toMatchObject({ status: 400, code: "invalid" });
  expect(limited).toMatchObject({ status: 429, code: "throttled" });
  expect(unavailable).toMatchObject({ status: 503, code: "service_unavailable" });
  expect(confirmationFailure(expired)).toEqual({ password: "", general: "Invalid or expired verification code." });
  expect(confirmationFailure(limited)).toEqual({ password: "", general: "Too many attempts. Try again in 30 seconds." });
  for (const error of [unavailable, new TypeError("Failed to fetch")]) {
    expect(confirmationFailure(error)).toEqual({ password: "", general: "The password couldn't be reset. Try again." });
  }
});

it("uses the singular duration for a one-minute verification challenge", () => {
  const value = { mfa_required: true, expires_in: 60, challenge: "test", factors: ["totp"], purpose: "login" } as MfaChallenge;
  render(<QueryClientProvider client={new QueryClient()}><MfaFlow challenge={value} embedded onCancel={vi.fn()} onComplete={vi.fn()} /></QueryClientProvider>);
  expect(screen.getByText("This sign-in expires in 1 minute. Restart sign-in if it expires.")).toBeVisible();
});

it("exposes each password check's state without a live region on the list", () => {
  render(<PasswordStrength password="abc" />);
  const list = screen.getByRole("list");
  expect(list.closest("[aria-live]")).toBeNull();
  expect(within(list).getAllByText("Not met")).toHaveLength(3);
});

it("announces an instruction on the password reveal button", () => {
  render(<PasswordInput aria-label="Password" />);
  fireEvent.click(screen.getByRole("button", { name: "Show password" }));
  const hide = screen.getByRole("button", { name: "Hide password" });
  expect(hide).not.toHaveAttribute("aria-pressed");
  expect(screen.getByLabelText("Password")).toHaveAttribute("type", "text");
});

it("passes the public site key to CAPTCHA on an embedded social sign-in resend", async () => {
  auth.config.mockResolvedValue({ turnstile_site_key: "test-turnstile" });
  auth.complete.mockResolvedValue({ mfa_required: true, expires_in: 300, challenge: "test", factors: ["email_code"], purpose: "risk" });
  const refusal = new StructuredApiError(400, { code: "captcha_required" });
  expect(refusal).toMatchObject({ status: 400, code: "captcha_required" });
  auth.resend.mockRejectedValue(refusal);
  render(<QueryClientProvider client={new QueryClient()}><SocialSignInButtons surface="staff" onSuccess={vi.fn()} /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Send a new code" }));
  expect(await screen.findByRole("group", { name: "test-turnstile" })).toBeInTheDocument();
});

