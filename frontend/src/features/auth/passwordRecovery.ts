import { plural, t } from "@lingui/core/macro";
import { authErrorMessage } from "../../lib/api/authErrorCopy";
import { fieldErrors, StructuredApiError } from "../../lib/api/errors";
import type {
  ForgotPasswordRequest,
  LegacyResetPasswordConfirm,
  OtpResetPasswordConfirm,
  PasswordResetAcknowledgement,
  PasswordUpdated,
} from "../../generated/api";
import { publicV1Request } from "../../lib/api";

export function confirmationFailure(error: unknown) {
  const passwordError = fieldErrors(error).new_password;
  if (error instanceof StructuredApiError && passwordError && (error.code === "password_policy" || error.code === "password_breached")) {
    return { password: error.code === "password_breached" ? authErrorMessage(error) : passwordError, general: "" };
  }
  const retry = t`The password couldn't be reset. Try again.`;
  if (!(error instanceof StructuredApiError) || error.status >= 500) return { password: "", general: retry };
  // Before the proof is verified every refusal reads the same, whatever the body carries: no field
  // (a password rule, an account hint) may be echoed, or the reset screen enumerates accounts.
  if (error.status === 400 && (error.code === "invalid" || !error.code)) {
    return { password: "", general: t`Invalid or expired verification code.` };
  }
  if (error.status === 429 && error.code !== "ip_blocked") {
    const seconds = Math.ceil(error.retryAfterSeconds ?? 0);
    return { password: "", general: seconds ? plural(seconds, {
      one: "Too many attempts. Try again in # second.", other: "Too many attempts. Try again in # seconds.",
    }) : t`Too many attempts. Try again later.` };
  }
  return { password: "", general: authErrorMessage(error, retry) };
}
export const RESEND_COOLDOWN_SECONDS = 60;

// Release 2 (one account per person): recovery is person (the default) or platform only.
export type RecoveryContext = { context: "platform" };
type ContextFields = RecoveryContext | { context?: "member" | "person" };

export function requestPasswordReset(payload: ForgotPasswordRequest & ContextFields, captchaHeaders: Record<string, string> = {}) {
  return publicV1Request<PasswordResetAcknowledgement>("/auth/forgot-password", {
    method: "POST",
    body: JSON.stringify(payload),
    headers: { ...captchaHeaders, ...(payload.context === "platform" ? { Authorization: "" } : {}) },
  });
}

export function confirmOtpPasswordReset(payload: OtpResetPasswordConfirm & ContextFields, captchaHeaders: Record<string, string> = {}) {
  return publicV1Request<PasswordUpdated>("/auth/reset-password", {
    method: "POST",
    body: JSON.stringify(payload),
    headers: { ...captchaHeaders, ...(payload.context === "platform" ? { Authorization: "" } : {}) },
  });
}

export function confirmLegacyPasswordReset(payload: LegacyResetPasswordConfirm) {
  return publicV1Request<PasswordUpdated>("/auth/reset-password", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function isRecoveryUnavailable(error: unknown) {
  return Boolean(
    error
      && typeof error === "object"
      && "code" in error
      && error.code === "recovery_unavailable",
  );
}
