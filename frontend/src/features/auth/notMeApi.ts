import { freezeBeforeAuthMutation } from "../../lib/api/authFreeze";
import type { NotMeResult as GeneratedResult } from "../../generated/api";
import { API_V1_URL } from "../../lib/api";
import { apiError } from "../../lib/api/errors";
import type { MfaChallenge, MfaCompleted } from "./mfaApi";

/**
 * `POST auth/security-alerts/not-me` (S-B). Token-only: no cookie and no bearer travel, and a
 * refusal is `security_alert_used` (400). `mfa_reset` names who may reset two-step sign-in.
 */
export type NotMeResult = GeneratedResult & {
  removed?: { phone: boolean; providers: string[]; authenticator: boolean; passkeys: number; recovery_codes: boolean;
    calendar_links?: number; older_calendar_links?: number; browser_alerts?: number; staff_invitations?: number };
  /** Only for an alert about a changed address: whether the old one is back (decision 2263d). */
  email_restored?: boolean | null;
  /** Set where password sign-in is off and a one-time sign-in link replaces the reset. */
  sign_in_link?: "sent" | "failed" | null;
  /** The account is waiting for deletion: the mail restores it. */
  deletion_pending?: boolean;
  /** The account became part of another one: nothing was changed. */
  linked_elsewhere?: boolean;
  /** The person has authority in a space and should look at what was made there. */
  check_spaces?: boolean;
  /** A space refused the change: its links no longer work, and it is closed once the space allows it. */
  closing_later?: boolean;
  /** Roles were given by invitations sent since the activity; they are reviewed after signing in. */
  staff_to_review?: boolean;
};

async function post<T>(body: Record<string, unknown>, route = "not-me", credentials: RequestCredentials = "omit"): Promise<T> {
  const response = await fetch(`${API_V1_URL}/auth/security-alerts/${route}`, {
    method: "POST", credentials, referrerPolicy: "no-referrer",
    headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw apiError(response.status, data, response.headers);
  return data as T;
}

/** What the link would remove. Reads only, so it may run before the person confirms. */
export const previewNotMe = (token: string) =>
  post<{ preview: boolean; removed?: NonNullable<NotMeResult["removed"]>; sign_in_link?: boolean; email_restored?: boolean; resend_link?: boolean;
    deletion_pending?: boolean; password_reset_requested?: boolean; linked_elsewhere?: boolean }>({ token, preview: true });

/** Ask for the one-time sign-in link of a used alert again. */
export const resendSignInLink = (token: string) =>
  post<{ sign_in_link: "sent" | "failed"; can_resend: boolean }>({ token, resend_link: true });

/** Spend a one-time sign-in link. Cookies are included so the new session can be set. */
export async function signInWithLink(signInToken: string): Promise<MfaChallenge | MfaCompleted> {
  await freezeBeforeAuthMutation("/auth/security-alerts/sign-in", "POST");
  return post<MfaChallenge | MfaCompleted>({ sign_in_token: signInToken }, "sign-in", "include");
}

export async function reportNotMe(token: string): Promise<NotMeResult> {
  await freezeBeforeAuthMutation("/auth/security-alerts/not-me", "POST");
  return post<NotMeResult>({ token });
}
