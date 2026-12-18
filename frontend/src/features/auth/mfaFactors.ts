import { t } from "@lingui/core/macro";
import type { MfaChallenge, MfaFactor } from "./mfaApi";

/**
 * What a challenge may be answered with, in the server's order. A challenge from before S-B
 * carries no `factors[]`: then it is the authenticator, with a recovery code as the fallback.
 */
export function availableFactors(challenge: MfaChallenge): MfaFactor[] {
  if (challenge.enrollment_required) return ["totp"];
  const known: MfaFactor[] = ["totp", "passkey", "recovery", "email_code"];
  const listed = (challenge.factors ?? ["totp", "recovery"]).filter(factor => known.includes(factor));
  return listed.length ? listed : ["totp", "recovery"];
}

/** A passkey can only be offered where the browser can run the ceremony. */
export function usableFactors(challenge: MfaChallenge, passkeysSupported: boolean) {
  const factors = availableFactors(challenge).filter(factor => factor !== "passkey" || passkeysSupported);
  return factors.length ? factors : availableFactors(challenge);
}

export const switchLabels = (): Record<MfaFactor, string> => ({
  totp: t`Use an authenticator code instead`,
  passkey: t`Use a passkey instead`,
  recovery: t`Use a recovery code instead`,
  email_code: t`Email me a code instead`,
});

/** Title, body and field label for one factor. `legacy` keeps the pre-S-B wording. */
export function stepCopy(challenge: MfaChallenge, factor: MfaFactor) {
  const risk = challenge.purpose === "risk" ? t`We don't recognise this device or network, so we need one more check.` : "";
  if (challenge.enrollment_required) {
    return { title: t`Set up two-step sign-in`, label: t`Authenticator code`,
      body: t`Add Space Works to your authenticator app to secure this account. Staff need two-step sign-in before the staff console opens. Once you're signed in you can also add a passkey from Account security.` };
  }
  if (factor === "passkey") {
    return { title: t`Use your passkey`, label: "",
      body: [risk, t`Confirm with the passkey on this device, or a phone or security key that holds it.`].filter(Boolean).join(" ") };
  }
  if (factor === "recovery") {
    return { title: t`Use a recovery code`, label: t`Recovery code`, body: [risk, t`Enter one of the recovery codes you saved. Each code works once.`].filter(Boolean).join(" ") };
  }
  if (factor === "email_code") {
    return { title: t`Check your email`, label: t`Emailed code`,
      body: [risk, t`We emailed you a 6-digit code. It works once.`].filter(Boolean).join(" ") };
  }
  const legacy = !challenge.factors;
  return { title: t`Enter your 6-digit code`, label: legacy ? t`Authenticator or recovery code` : t`Authenticator code`,
    body: legacy ? t`Enter the code from your authenticator app, or one of your recovery codes.`
      : [risk, t`Enter the code from your authenticator app.`].filter(Boolean).join(" ") };
}
