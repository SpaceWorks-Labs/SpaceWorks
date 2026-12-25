import { useEffect, useState } from "react";
import { getAccessToken, refreshAccessToken } from "../../lib/api";
import { sessionUnknownError, sessionUnknownMessage } from "../../lib/api/errors";
import type { SessionContext } from "../../lib/api/sessionContext";
import { refreshUnreachable } from "../../lib/api/sessionTokens";

/** "unknown": the server could not be asked (no response, 429, 5xx), which is not a refusal. */
export type SessionAnswer = "in" | "out" | "unknown";

/**
 * Is this browser still signed in? The one question for every page that would otherwise show a sign-in form
 * (screens-08-r2 F1): "out" only after a real refusal, so an outage never asks a signed-in person to sign in.
 */
export async function checkSession(context?: SessionContext): Promise<SessionAnswer> {
  try { if (await refreshAccessToken(context)) return "in"; }
  catch { return "unknown"; }
  return refreshUnreachable(context) ? "unknown" : "out";
}

/** The same question for a chain that already handles errors: an unknown answer is a retryable error. */
export async function restoreSession(context?: SessionContext): Promise<boolean> {
  const answer = await checkSession(context);
  if (answer === "unknown") throw sessionUnknownError();
  return answer === "in";
}

/** Asks once on mount (or once `enabled`), and again whenever the page sets "checking" (its Retry).
 *  `keepToken`: a page that already holds an access token does not ask. */
export function useSessionCheck(context?: SessionContext, { enabled = true, keepToken = false } = {}) {
  const [session, setSession] = useState<"checking" | SessionAnswer>(() => keepToken && getAccessToken(context) ? "in" : "checking");
  useEffect(() => {
    if (!enabled || session !== "checking") return;
    let active = true;
    void checkSession(context).then(answer => { if (active) setSession(answer); });
    return () => { active = false; };
  }, [session, context, enabled]);
  return [session, setSession] as const;
}

/** The layout state of a page that could not find out. */
export const sessionUnknownState = (onRetry: () => void) => ({ status: "error" as const, error: sessionUnknownMessage(), onRetry });
