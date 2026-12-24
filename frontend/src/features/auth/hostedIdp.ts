import { ph, t } from "@lingui/core/macro";
import { publicV1Request, staffRequest } from "../../lib/api";
import { authErrorMessage } from "../../lib/api/authErrorCopy";
import { StructuredApiError } from "../../lib/api/errors";
import { safeReturnPath } from "../inventory/publicInventory/cartHandoff";
import type { SocialIdentity } from "./LinkedSignInList";
import type { MfaChallenge } from "./mfaApi";
import type { SocialConfig, SocialLoginResult } from "./socialSdk";
import { requireUrl, safeExternalUrl } from "../../lib/urlSafety";

/**
 * Supabase Auth and Firebase Auth sign-in (decision 949). The hosted service proves who the person
 * is; SpaceWorks keeps its own account, roles and two-step sign-in. Every attempt first takes a
 * one-time member nonce bound to this origin, then posts the hosted token to
 * `auth/social/hosted/<slug>/exchange` (sign in) or `/link` (signed-in member). The server checks
 * signature, freshness and single use; the browser never stores the token.
 *
 * Supabase: no SDK. The browser leaves for `<project>/auth/v1/authorize` and comes back to
 * `SUPABASE_CALLBACK_PATH` with the token in the URL fragment, which is cleared at once.
 * Firebase: the SDK is loaded only when a Firebase button is pressed (popup, redirect fallback).
 */
/** A refusal this module wrote itself, already translated, so it may be shown as written. */
export class HostedIdpError extends Error {}

/** Our own refusals read as written and a server refusal gets its auth copy; anything else (a network
 * TypeError, SDK text in English) gets the generic translated line, never its raw message. */
export function hostedFailureMessage(failure: unknown) {
  const fallback = t`Identity-provider sign-in failed.`;
  if (failure instanceof HostedIdpError) return failure.message;
  return failure instanceof StructuredApiError ? authErrorMessage(failure, fallback) : fallback;
}

export type HostedKind = "supabase" | "firebase";
export type HostedIntent = "signin" | "link";
export type HostedProvider = {
  key: `oidc:${string}`;
  slug: string;
  kind: HostedKind;
  displayName: string;
  upstream: string[];
  projectUrl: string;
  firebase: { apiKey: string; authDomain: string; projectId: string };
};
type Pending = { slug: string; kind: HostedKind; nonce: string; intent: HostedIntent; returnTo: string; upstream: string };
export type HostedResult = SocialLoginResult | MfaChallenge;

export const SUPABASE_CALLBACK_PATH = "/auth/supabase/callback";
const PENDING_KEY = "spaceworks.hosted.pending";

/** The enabled hosted providers in the public config, in its order. */
export function hostedProviders(config: SocialConfig | undefined): HostedProvider[] {
  const rows: HostedProvider[] = [];
  for (const [key, value] of Object.entries(config ?? {})) {
    if (!key.startsWith("oidc:") || !value || typeof value !== "object" || !("kind" in value) || !value.enabled) continue;
    if (value.kind !== "supabase" && value.kind !== "firebase") continue;
    rows.push({
      key: key as `oidc:${string}`, slug: key.slice(5), kind: value.kind, displayName: value.display_name,
      upstream: value.upstream_providers?.length ? value.upstream_providers : ["google"],
      projectUrl: value.project_url ?? "",
      firebase: { apiKey: value.api_key ?? "", authDomain: value.auth_domain ?? "", projectId: value.project_id ?? "" },
    });
  }
  return rows;
}

/** Brand names of upstream sign-in choices (not translated). */
export function upstreamLabel(upstream: string) {
  const names: Record<string, string> = { google: "Google", github: "GitHub", apple: "Apple", microsoft: "Microsoft", // i18n-ignore: brand names
    azure: "Microsoft", facebook: "Facebook", twitter: "X", gitlab: "GitLab", discord: "Discord", linkedin_oidc: "LinkedIn", // i18n-ignore: brand names
    slack_oidc: "Slack", yahoo: "Yahoo" }; // i18n-ignore: brand names
  return names[upstream] ?? upstream;
}

async function hostedNonce(provider: HostedProvider) {
  const { nonce } = await publicV1Request<{ nonce: string }>("/auth/social/nonce", {
    method: "POST",
    body: JSON.stringify({ provider: provider.key, surface: "member", delivery: "web", client_platform: "web" }),
  });
  return nonce;
}

function currentPath() {
  return safeReturnPath(`${window.location.pathname}${window.location.search}`) ?? "/";
}

function remember(pending: Pending) {
  try {
    window.sessionStorage.setItem(PENDING_KEY, JSON.stringify(pending));
  } catch {
    throw new HostedIdpError(t`Browser storage is required for secure identity-provider sign-in.`);
  }
}

/** The attempt this tab started, once: read and removed together so a second mount finds nothing. */
export function takePending(kind: HostedKind): Pending | null {
  try {
    const raw = window.sessionStorage.getItem(PENDING_KEY);
    const value = raw ? (JSON.parse(raw) as Partial<Pending>) : null;
    if (!value || value.kind !== kind || typeof value.slug !== "string" || typeof value.nonce !== "string") return null;
    window.sessionStorage.removeItem(PENDING_KEY);
    return { slug: value.slug, kind, nonce: value.nonce, intent: value.intent === "link" ? "link" : "signin",
      returnTo: safeReturnPath(value.returnTo) ?? "/", upstream: typeof value.upstream === "string" ? value.upstream : "" };
  } catch {
    return null;
  }
}

/** True on the page load that returns from a Firebase redirect this tab started for `intent`. */
export function hasPendingFirebase(intent: HostedIntent) {
  try {
    const raw = window.sessionStorage.getItem(PENDING_KEY);
    const value = raw ? (JSON.parse(raw) as Partial<Pending>) : null;
    return value?.kind === "firebase" && (value.intent ?? "signin") === intent;
  } catch {
    return false;
  }
}

/** Reads, without using it up, whether this tab started a link; false when it started a sign-in or nothing. */
export function isLinkingHosted(kind: HostedKind) {
  try {
    const value = JSON.parse(window.sessionStorage.getItem(PENDING_KEY) ?? "null") as Partial<Pending> | null;
    return value?.kind === kind && value.intent === "link";
  } catch {
    return false;
  }
}

export function exchangeHostedToken(slug: string, token: string, nonce: string) {
  return publicV1Request<HostedResult>(`/auth/social/hosted/${encodeURIComponent(slug)}/exchange`, {
    method: "POST", credentials: "include", body: JSON.stringify({ token, nonce, surface: "member" }),
  });
}

export function linkHostedToken(slug: string, token: string, nonce: string) {
  return staffRequest<SocialIdentity>(`/auth/social/hosted/${encodeURIComponent(slug)}/link`, {
    method: "POST", body: JSON.stringify({ token, nonce }),
  });
}

/** Leaves for Supabase's hosted sign-in; the callback page finishes it. */
export async function beginSupabase(provider: HostedProvider, upstream: string, intent: HostedIntent) {
  const nonce = await hostedNonce(provider);
  remember({ slug: provider.slug, kind: "supabase", nonce, intent, returnTo: currentPath(), upstream });
  const target = new URL(`${provider.projectUrl}/auth/v1/authorize`);
  target.searchParams.set("provider", upstream);
  target.searchParams.set("redirect_to", `${window.location.origin}${SUPABASE_CALLBACK_PATH}`);
  window.location.assign(requireUrl(safeExternalUrl(target.toString()), t`The sign-in address is invalid.`));
}

/** The Supabase access token from this page's fragment, cleared from the address bar immediately. */
export function takeSupabaseFragment(): { token: string; error: string } {
  const fragment = new URLSearchParams(window.location.hash.replace(/^#/, ""));
  if (window.location.hash) {
    window.history.replaceState(window.history.state, "", `${window.location.pathname}${window.location.search}`);
  }
  return { token: fragment.get("access_token") ?? "", error: fragment.get("error_description") ?? fragment.get("error") ?? "" };
}

type FirebaseSdk = {
  app: typeof import("firebase/app");
  auth: typeof import("firebase/auth");
};

async function loadFirebase(): Promise<FirebaseSdk> {
  const [app, auth] = await Promise.all([import("firebase/app"), import("firebase/auth")]);
  return { app, auth };
}

function firebaseAuth(sdk: FirebaseSdk, provider: HostedProvider) {
  const name = `spaceworks-signin-${provider.slug}`;
  const existing = sdk.app.getApps().find(candidate => candidate.name === name);
  if (existing) return sdk.auth.getAuth(existing);
  const app = sdk.app.initializeApp({
    apiKey: provider.firebase.apiKey, authDomain: provider.firebase.authDomain, projectId: provider.firebase.projectId,
  }, name);
  // Session-only persistence, cleared again by `signOut` below: Firebase never keeps a sign-in here.
  return sdk.auth.initializeAuth(app, {
    persistence: sdk.auth.browserSessionPersistence, popupRedirectResolver: sdk.auth.browserPopupRedirectResolver,
  });
}

function upstreamProvider(sdk: FirebaseSdk, upstream: string) {
  if (upstream === "google") return new sdk.auth.GoogleAuthProvider();
  if (upstream === "github") return new sdk.auth.GithubAuthProvider();
  if (upstream === "facebook") return new sdk.auth.FacebookAuthProvider();
  if (upstream === "twitter") return new sdk.auth.TwitterAuthProvider();
  return new sdk.auth.OAuthProvider(`${upstream}.com`);
}

const REDIRECT_CODES = new Set(["auth/popup-blocked", "auth/operation-not-supported-in-this-environment"]);

/** Firebase popup (redirect when the popup is blocked). Returns null when it left for the redirect. */
export async function runFirebase(provider: HostedProvider, upstream: string, intent: HostedIntent) {
  const nonce = await hostedNonce(provider);
  const sdk = await loadFirebase();
  const auth = firebaseAuth(sdk, provider);
  try {
    const credential = await sdk.auth.signInWithPopup(auth, upstreamProvider(sdk, upstream));
    const token = await credential.user.getIdToken();
    await sdk.auth.signOut(auth).catch(() => console.warn("Firebase sign-out failed after obtaining an identity proof."));
    return { token, nonce };
  } catch (failure) {
    const code = typeof failure === "object" && failure && "code" in failure ? String(failure.code) : "";
    if (!REDIRECT_CODES.has(code)) throw new HostedIdpError(t`${ph({ displayName: provider.displayName })} sign-in was cancelled or failed.`);
    remember({ slug: provider.slug, kind: "firebase", nonce, intent, returnTo: currentPath(), upstream });
    await sdk.auth.signInWithRedirect(auth, upstreamProvider(sdk, upstream));
    return null;
  }
}

/** Finishes a Firebase redirect this tab started for `intent`; null when this page load is not one. */
export async function finishFirebaseRedirect(config: SocialConfig | undefined, intent: HostedIntent) {
  if (!hasPendingFirebase(intent)) return null;
  const pending = takePending("firebase");
  const provider = hostedProviders(config).find(row => row.slug === pending?.slug && row.kind === "firebase");
  if (!pending || !provider) return null;
  const sdk = await loadFirebase();
  const auth = firebaseAuth(sdk, provider);
  const credential = await sdk.auth.getRedirectResult(auth);
  if (!credential) throw new HostedIdpError(t`${ph({ displayName: provider.displayName })} sign-in was cancelled or failed.`);
  const token = await credential.user.getIdToken();
  await sdk.auth.signOut(auth).catch(() => console.warn("Firebase sign-out failed after obtaining an identity proof."));
  return { pending, token };
}
