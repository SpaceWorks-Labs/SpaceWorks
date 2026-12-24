import { safeReturnPath } from "../inventory/publicInventory/cartHandoff";

const RETURN_PREFIX = "spaceworks.social.next.";
export const RETURN_PENDING = "spaceworks.social.next";
const MAX_NEXT_LENGTH = 512; // backend safe_next.MAX_NEXT_LENGTH

/**
 * 1.0.0 row 29: a sign-in started on `member?next=<path>` must land on that path. The provider round
 * trip returns to the bare page (the registered redirect URI carries no query), so the same-origin
 * relative `next` rides in session storage under the attempt's state. Never an absolute URL.
 */
export function rememberReturnPath(state: string) {
  const next = pageReturnPath();
  if (next) window.sessionStorage.setItem(`${RETURN_PREFIX}${state}`, next);
}

/** This page's `next`, when it is a same-origin relative path the server will also accept. */
function pageReturnPath() {
  const next = safeReturnPath(new URLSearchParams(window.location.search).get("next"));
  return next && next.length <= MAX_NEXT_LENGTH ? next : undefined;
}

/** The start body's `next`: the server binds it to the attempt and echoes it from the callback. */
export function nextField() {
  const next = pageReturnPath();
  return next ? { next } : {};
}

/** The `next` a finished provider sign-in should go to, once; re-validated as a same-origin relative path. */
export function takeSocialReturnPath(): string | undefined {
  try {
    const value = window.sessionStorage.getItem(RETURN_PENDING);
    window.sessionStorage.removeItem(RETURN_PENDING);
    return safeReturnPath(value);
  } catch {
    return undefined;
  }
}

/** The attempt's callback arrived: its remembered path becomes the pending one, once. */
export function settleReturnPath(state: string) {
  const next = window.sessionStorage.getItem(`${RETURN_PREFIX}${state}`);
  window.sessionStorage.removeItem(`${RETURN_PREFIX}${state}`);
  if (next) window.sessionStorage.setItem(RETURN_PENDING, next);
}
