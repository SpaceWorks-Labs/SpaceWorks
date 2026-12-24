import { t } from "@lingui/core/macro";

/** Why the panel's one submit button is off: the first thing the borrower still has to do (screens-09-r2 F6). */
export function requestBlockReason(state: {
  signedOut: boolean; checkingAccount: boolean; nothingChosen: boolean; choiceUnavailable: boolean; contactIncomplete: boolean;
  purpose: string; pickupProblem: string; earlierRequest: boolean; needsPresence: boolean;
}) {
  if (state.signedOut) return t`Sign in to send a request.`;
  if (state.checkingAccount) return t`Your account has to be confirmed first.`;
  if (state.earlierRequest) return t`Check your earlier request first.`;
  if (state.nothingChosen) return t`Add an item to continue.`;
  if (state.needsPresence) return t`Check in at the space to borrow these items.`;
  if (state.contactIncomplete) return t`Fill in your name, phone and email, and the code we sent.`;
  if (state.pickupProblem) return state.pickupProblem;
  if (!state.purpose.trim()) return t`Say what you need the items for.`;
  if (state.choiceUnavailable) return t`Choose the event, booking or kit again.`;
  return undefined;
}
