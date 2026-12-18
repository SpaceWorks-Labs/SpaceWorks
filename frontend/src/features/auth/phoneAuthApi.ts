import type { PasswordLoginResponse } from "../../lib/api";
import { publicV1Request } from "../../lib/api";
import type { MfaChallenge } from "./mfaApi";
import { tokenHeaders } from "../../components/auth/useTurnstileGate";

/** Seconds before "Send a new code" unlocks again. The server answers every start identically, so this is client-side only. */
export const PHONE_RESEND_SECONDS = 60;

const anonymous = (token?: string) => ({ Authorization: "", ...tokenHeaders(token) });

/** Ask for a sign-in (or, for an archived phone-only account, a restore) code. Always 200 with the same acknowledgement. */
export function startPhoneCode(phone: string, captchaToken?: string) {
  return publicV1Request<{ detail: string }>("/auth/phone/login/start", {
    method: "POST", credentials: "include", headers: anonymous(captchaToken), body: JSON.stringify({ phone }),
  });
}

/** Exchange the code for a member session, or an MFA challenge when the account needs a second step. */
export function confirmPhoneLogin(phone: string, code: string, captchaToken?: string) {
  return publicV1Request<PasswordLoginResponse | MfaChallenge>("/auth/phone/login/confirm", {
    method: "POST", credentials: "include", headers: anonymous(captchaToken), body: JSON.stringify({ phone, code }),
  });
}

export type RestoreResult = import("../../generated/api").AccountRestoreResult;

export function restoreByPhone(phone: string, code: string, newPassword: string) {
  return publicV1Request<RestoreResult>("/auth/account/restore/phone", {
    method: "POST", headers: anonymous(), body: JSON.stringify({ phone, code, new_password: newPassword }),
  });
}

export type RestoreSocialStart = { authorization_url: string; state: string; nonce: string; expires_in: number };

export function startSocialRestore(username: string, provider: string, redirectUri: string) {
  return publicV1Request<RestoreSocialStart>("/auth/account/restore/social/start", {
    method: "POST", headers: anonymous(), body: JSON.stringify({ username, provider, redirect_uri: redirectUri }),
  });
}

export function completeSocialRestore(input: { state: string; nonce: string; code?: string; id_token?: string }) {
  return publicV1Request<RestoreResult>("/auth/account/restore/social/complete", {
    method: "POST", headers: anonymous(), body: JSON.stringify(input),
  });
}
