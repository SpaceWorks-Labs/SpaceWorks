import { freezeBeforeAuthMutation, suspendPushForRefresh, resumePushAfterRefresh, queuePrivacyFreeze } from "./authFreeze";
import { beforeSessionTransition, markSessionUnknown, SessionNavigationInterrupted } from "../telemetry/sessionFence";
import { removeStorage } from "../safeStorage";
import { configuredApiUrl } from "../runtimeConfig";
import { clearOfflineCards, rememberOfflineCardOwner } from "../../features/members/memberCard/offlineCard";
import { clearToasts } from "../../components/ui/toastStore";
import { clearJobs } from "../../components/ui/jobStore";
import { clearOfflineAttendees } from "../../features/staff/offlineAttendeeCleanup";
import { currentSessionContext, notifySessionCleared, offlineSessionPrefix, type SessionContext, type SessionEnd } from "./sessionContext";
import { browserSessionIdentity } from "./reauthentication";
import { deskToSignOut, holdDeskSignOut, pendingDeskSignOut, releaseDeskSignOut } from "./deskSignOut";
import { apiError } from "./errors";
import { releaseUnsavedWork, resumeUnsavedWork } from "../unsavedWork";

type Session = { token: string; owner?: string; generation: number; refresh: Promise<boolean> | null;
  /** The last refresh got no answer about the cookie (no response, 429, 5xx), so nobody was refused. */
  unreachable?: boolean };
const sessions = new Map<SessionContext, Session>();
const expiredListeners = new Map<SessionContext, Set<() => void>>();
const session = (context: SessionContext) => {
  if (!sessions.has(context)) sessions.set(context, { token: "", generation: 0, refresh: null });
  return sessions.get(context)!;
};
export const getSessionGeneration = (context: SessionContext) => session(context).generation;
/** In-memory cache privacy identity only; never an authorization decision. */
export const getSessionOwner = (context: SessionContext) => session(context).owner ?? "";
export const getAccessToken = (context = currentSessionContext()) => session(context).token;
/** After a refresh that answered false: true means the server could not say, so the person may still be signed in. */
export const refreshUnreachable = (context = currentSessionContext()) => Boolean(session(context).unreachable);
/** Cache ownership, not authorization: cookie refresh may establish the identity later. */
export const hasSessionIdentity = (context = currentSessionContext()) => Boolean(session(context).token || session(context).owner);
export function offlineAccountScope(resource: string, context = currentSessionContext()) {
  const identity = browserSessionIdentity(getAccessToken(context)) || session(context).owner || "anonymous";
  return `${offlineSessionPrefix(context)}${encodeURIComponent(identity)}:${resource}`;
}
export function cleanupLegacyAccessToken() { removeStorage("makerspace.access"); }
export function authHeaders(context = currentSessionContext()): HeadersInit {
  const token = getAccessToken(context);
  return token ? { Authorization: `Bearer ${token}` } : {};
}

/** Cache privacy only. Account kind and tenant authorization stay server-owned. */
function tokenOwner(token: string): string | undefined {
  try {
    const payload = JSON.parse(atob(token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/")));
    return payload.user_id || payload.sub ? String(payload.user_id ?? payload.sub) : undefined;
  } catch { return undefined; }
}

export function setAccessToken(token: string, context = currentSessionContext()) {
  if (beforeSessionTransition()) throw new SessionNavigationInterrupted();
  const state = session(context);
  state.generation++;
  state.refresh = null;
  const owner = tokenOwner(token);
  if (!owner || owner !== state.owner) { clearJobs(context); clearToasts(context); }
  state.owner = owner;
  notifySessionCleared(context, "signed_in");
  void clearOfflineAttendees(context);
  if (context === "person") rememberOfflineCardOwner(token);
  state.token = token;
  cleanupLegacyAccessToken();
  // Signed in again beside a form that stayed on screen: its text can be saved, so it is guarded again.
  resumeUnsavedWork();
}

export function clearAccessToken(context = currentSessionContext(), end: SessionEnd = "signed_out") {
  queuePrivacyFreeze(); markSessionUnknown();
  const state = session(context);
  // Nobody was signed in on this page: a restore that found no session, which is not a person signing out.
  const ended = state.token || state.owner ? end : "expired";
  // A signed-out person can no longer save, so a sign-out or an expired session is never held by "Leave without saving?".
  if (state.token || state.owner) releaseUnsavedWork();
  state.generation++;
  state.token = "";
  state.owner = undefined;
  state.refresh = null;
  clearJobs(context); clearToasts(context);
  if (context === "person") clearOfflineCards();
  const cleanup = clearOfflineAttendees(context);
  notifySessionCleared(context, ended);
  cleanupLegacyAccessToken();
  return cleanup;
}

export function addAuthExpiredListener(listener: () => void, context = currentSessionContext()) {
  if (!expiredListeners.has(context)) expiredListeners.set(context, new Set());
  expiredListeners.get(context)!.add(listener);
  return () => { expiredListeners.get(context)?.delete(listener); };
}
export function expireStaffAuthSession(context = currentSessionContext(), end: SessionEnd = "expired") {
  const cleanup = clearAccessToken(context, end);
  expiredListeners.get(context)?.forEach(listener => listener());
  return cleanup;
}

/** Clear this account's session (person or platform). Never clear another account merely
 * because it shares an email or the same browser. */
export async function clearAccountSessions(context = currentSessionContext()) {
  const owner = session(context).owner;
  const contexts = [...sessions.keys()].filter(key => key === context || (owner && session(key).owner === owner));
  await Promise.all(contexts.map(key => expireStaffAuthSession(key, "signed_out")));
  return owner;
}

const authUrl = (action: string) => `${configuredApiUrl().replace(/\/api$/, "/api/v1")}/auth/${action}`;
const refreshOptions = (context: SessionContext): RequestInit => ({
  method: "POST", credentials: "include",
  headers: { "X-Refresh-CSRF": "1", "Content-Type": "application/json" },
  body: JSON.stringify({ context }),
});

export function refreshAccessToken(context = currentSessionContext()): Promise<boolean> {
  // The last person's sign-out at a shared desk is not confirmed yet: their cookie must not be used (decision 2243).
  const signingOut = () => context === "person" && pendingDeskSignOut() !== null;
  const state = session(context);
  if (signingOut()) { state.unreachable = false; return Promise.resolve(false); }
  if (state.refresh) return state.refresh;
  const generation = state.generation;
  const pending = (async () => {
    const suspended = await suspendPushForRefresh();
    const response = await fetch(authUrl("refresh"), refreshOptions(context)).catch(() => null);
    state.unreachable = !response || !(response.ok || response.status === 401 || response.status === 403);
    if (!response?.ok) return false;
    const body = await response.json().catch(() => ({})) as { access?: string };
    // A sign-in page of the network, for example, answers 200 without a session.
    if (!body.access) state.unreachable = true;
    if (typeof body.access !== "string" || !body.access || state.generation !== generation || signingOut()) return false;
    const owner = tokenOwner(body.access);
    if (state.owner && owner !== state.owner) {
      // A different tab may have replaced this context's cookie. Never replay the
      // old account's request under that account or retain its cached data.
      expireStaffAuthSession(context);
      return false;
    }
    if (beforeSessionTransition()) return false;
    await resumePushAfterRefresh(suspended, body.access);
    if (state.generation !== generation || signingOut()) return false;
    // Rotation keeps the generation: concurrent requests from this session can retry.
    state.token = body.access;
    state.owner = owner;
    if (context === "person") rememberOfflineCardOwner(body.access);
    return true;
  })().finally(() => { if (state.refresh === pending) state.refresh = null; });
  state.refresh = pending;
  return pending;
}

/** A connection that never answers must not keep the last person's page on screen (screens-08-r5 F2). */
export const SIGN_OUT_TIMEOUT_MS = 10_000;

/** Rejects when the server did not confirm, since the sign-in cookie may then still work. */
export async function logout(context = currentSessionContext()): Promise<void> {
  const desk = context === "person" ? deskToSignOut() : null;
  if (desk) { holdDeskSignOut(desk); clearAccessToken(context); }
  await freezeBeforeAuthMutation("/auth/logout", "POST");
  // Fence an in-flight refresh before waiting for the server's cookie deletion.
  clearAccessToken(context);
  const response = await fetch(authUrl("logout"), { ...refreshOptions(context), signal: AbortSignal.timeout(SIGN_OUT_TIMEOUT_MS) });
  if (!response.ok) throw apiError(response.status, await response.json().catch(() => ({})), response.headers);
  if (desk) releaseDeskSignOut();
}
