import { useEffect, useRef } from "react";
import { useLocation } from "react-router-dom";

import { pendingGuardianLink, useGuardianLinkArrival } from "../community/member/guardianLink";
import { takeSocialReturnPath } from "../auth/socialSdk";
import { safeReturnPath } from "../inventory/publicInventory/cartHandoff";

/**
 * 1.0.0 row 29: `member?next=<path>` (for example "Sign in to borrow") opens sign-in at once and,
 * after any sign-in (password, passkey, Google/Apple popup or an identity-provider redirect), goes
 * back to `next`. A visitor who is already signed in goes straight there. `next` is only ever a
 * same-origin relative path (`safeReturnPath`), so this can never become an open redirect.
 */
export function useMemberReturn(search: URLSearchParams, { unauthenticated, signedIn, openSignIn }: {
  unauthenticated: boolean; signedIn: boolean; openSignIn: () => void;
}) {
  const returnTo = safeReturnPath(search.get("next"));
  useEffect(() => { if (returnTo && unauthenticated) openSignIn(); }, [returnTo, unauthenticated, openSignIn]);
  // persona-fx-public r2 F1: "Join now" (`?mode=signup`) and "Get a day pass" (`#day-passes`) need an account
  // first, so a signed-out arrival opens the panel at once. Once per arrival: signing out later does not reopen it.
  const arrived = useRef(false);
  const { hash } = useLocation();
  // The e-mailed guardian link needs an account too (screens-07 r2 F1).
  useGuardianLinkArrival();
  const wantsAccount = search.get("mode") === "signup" || hash === "#day-passes" || hash.startsWith("#guardian=") || pendingGuardianLink() !== null;
  useEffect(() => {
    if (!unauthenticated || !wantsAccount || arrived.current) return;
    arrived.current = true;
    openSignIn();
  }, [unauthenticated, wantsAccount, openSignIn]);
  useEffect(() => {
    const here = window.location.pathname + window.location.search + window.location.hash;
    if (returnTo && signedIn && returnTo !== here) window.location.replace(returnTo);
  }, [returnTo, signedIn]);
  /** Where to go once sign-in succeeds: this page's `next`, else one carried across a provider redirect. */
  return { returnTo, afterSignIn: () => returnTo ?? takeSocialReturnPath() };
}
