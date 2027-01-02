import { t } from "@lingui/core/macro";

import type { StructuredApiError } from "../../lib/api";
import { isFormChanged } from "../../lib/api/errors";
import { knownReason } from "./publicErrorState";

/** The place was already held, for instance after a lost reply: what was sent now was not stored (api-contract-r2 F6). */
export const alreadyRegisteredText = (answered: boolean) => answered
  ? t`You are already registered. Your first answers were kept.` : t`You are already registered.`;

/**
 * persona-fx-public r3 F2: a registration refusal the visitor can act on, by the server's CODE and in their
 * language. The server's own sentence is never shown (it is English and may say too much); an unknown code
 * gets the generic sentence. A promo or invitation code that cannot be used has one code for every cause, so
 * the form names the field without telling a real code from a spent one.
 */
export function registrationRefusal(error: StructuredApiError, { codeEntered = true }: { codeEntered?: boolean } = {}): string {
  switch (error.code) {
    case "email_verification_required": return t`Verify your email address to use your invitation. The code is in the email we sent you.`;
    case "host_waiver_required": return t`The host's waiver has changed. Read it again and accept it to register.`;
    case "invalid_transition": return t`This event is not open for registration.`;
    case "promo_code_invalid": return t`That promo code can't be used. Check it, or register without it.`;
    // persona-fx-public r4 F2: with no code typed the account's address was checked; say that, and nothing about codes.
    case "invitation_invalid": return codeEntered ? t`That invitation code can't be used. Check it, or ask the organiser for a new one.`
      : t`Your account's email address isn't on the invitation list. Enter your invitation code, or ask the organiser.`;
  }
  if (isFormChanged(error)) return error.message;
  return knownReason(error) || t`The registration could not be submitted.`;
}
