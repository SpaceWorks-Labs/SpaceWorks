import { t } from "@lingui/core/macro";
import { MfaFlow } from "../auth/MfaFlow";
import { isMfaChallenge, type MfaChallenge } from "../auth/mfaApi";
import { lazy, useCallback, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { AuthLayout } from "../../components/layouts";
import { SegmentedControl } from "../../components/ui";
import { AuthStepCard } from "../auth/AuthStepCard";
import { PasswordInput } from "../auth/PasswordInput";
import { PasswordStrength } from "../auth/PasswordStrength";
import {
  publicV1Request,
  setAccessToken,
  staffRequest,
  type PasswordLoginRequest,
  type PasswordLoginResponse,
} from "../../lib/api";
import { SocialSignInButtons } from "../auth/SocialSignInButtons";
import { usePublicSignInConfig } from "../auth/usePublicSignInConfig";
import { PhoneSignInStep } from "../auth/PhoneSignInStep";
import { PasskeySignInButton } from "../auth/passkeys/PasskeySignInButton";
import { usePasskeySignIn } from "../auth/passkeys/usePasskeySignIn";
import { tokenHeaders, useTurnstileGate } from "../../components/auth/useTurnstileGate";
import { authErrorCode, authErrorMessage } from "../../lib/api/authErrorCopy";
import { onSessionCleared } from "../../lib/api/sessionContext";
import { getSessionGeneration } from "../../lib/api/sessionTokens";
import { LegalLinks } from "../legal/LegalLinks";
import { UsernameField, usernameUsable } from "../profile/username/UsernameField";
import type { UsernameStatus } from "../profile/username/usernameApi";
import { BoxArt } from "../../components/BoxSpinner";
import { Smartphone } from "lucide-react";
import { LiveStatus } from "../../components/ui/LiveStatus";

const AuthShowcase = lazy(() => import("../auth/AuthShowcase").then((m) => ({ default: m.AuthShowcase })));

export function MemberAuthPanel({
  onAuthenticated,
  makerspaceSlug = "",
  tenantBrand,
  embedded = false,
  eyebrow,
  loginTitle,
  verifyExistingEmail = false,
  context,
  footer,
  initialMode = "login",
}: {
  /** Runs once the tokens are stored (the host loads who just signed in); the panel waits for it instead of flashing the form again. */
  onAuthenticated: () => void | Promise<void>;
  makerspaceSlug?: string;
  tenantBrand?: { name: string; logo?: string };
  /** true inside another page (an action card, a ticket panel): no logo, no brand panel, no h1. */
  embedded?: boolean;
  /** Page variant only: a line naming why sign-in is being asked for (e.g. an invitation). */
  eyebrow?: string;
  /** Heading for the sign-in mode where "Member sign in" would be wrong (the staff console). */
  loginTitle?: string;
  verifyExistingEmail?: boolean;
  /** Shown above the form, e.g. the reason for signing in or an error from the host page. */
  context?: ReactNode;
  /** Shown after the form, e.g. a way to back out of the host flow. */
  footer?: ReactNode;
  /** persona-fx-public F12: "Join" links open Create account (`?mode=signup`); spaces without self sign-up still get sign-in. */
  initialMode?: "login" | "signup";
}) {
  const [mfaChallenge, setMfaChallenge] = useState<MfaChallenge>();
  const [mode, setMode] = useState<"login" | "signup">(initialMode);
  const [displayName, setDisplayName] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  // Decision 308: every new account chooses a username at sign-up.
  const [username, setUsername] = useState("");
  const [usernameStatus, setUsernameStatus] = useState<UsernameStatus>("idle");
  const onUsernameStatus = useCallback((next: UsernameStatus) => setUsernameStatus(next), []);
  const [password, setPassword] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [errorCode, setErrorCode] = useState<string>();
  const [notice, setNotice] = useState("");
  const [verificationOnly, setVerificationOnly] = useState(verifyExistingEmail);
  const [finishing, setFinishing] = useState(false);
  const [phoneStep, setPhoneStep] = useState(false);
  const [verificationCode, setVerificationCode] = useState("");
  const mounted = useRef(false);
  const intent = useRef(0);
  const request = useRef<(() => boolean) | null>(null);
  const installing = useRef(false);
  const verificationOwner = useRef(getSessionGeneration("person"));
  const [providerVersion, setProviderVersion] = useState(0);
  const { selfServeAccounts, passwordLogin, passkeysEnabled, phoneLogin, turnstileSiteKey } = usePublicSignInConfig();
  const captureIntent = useCallback(() => {
    const generation = getSessionGeneration("person");
    const current = intent.current;
    return () => mounted.current && intent.current === current && generation === getSessionGeneration("person");
  }, []);
  const begin = () => {
    if (request.current) return null;
    intent.current += 1;
    const owns = captureIntent();
    request.current = owns;
    setPending(true);
    return owns;
  };
  const end = (owns: () => boolean) => {
    if (request.current !== owns) return;
    request.current = null;
    if (mounted.current) setPending(false);
  };
  useLayoutEffect(() => {
    mounted.current = true;
    const reset = () => {
      intent.current += 1;
      request.current = null;
      setPending(false); setFinishing(false); setPassword(""); setError(""); setErrorCode(undefined); setNotice("");
      setMode(initialMode); setPhoneStep(false); setMfaChallenge(undefined);
      setEmail(""); setDisplayName(""); setPhone(""); setUsername("");
      setVerificationOnly(false); setVerificationCode("");
    };
    reset();
    if (verifyExistingEmail) {
      verificationOwner.current = getSessionGeneration("person");
      setVerificationOnly(true);
    }
    const unsubscribe = onSessionCleared(context => { if (context === "person" && !installing.current) { reset(); setProviderVersion(version => version + 1); } });
    return () => { mounted.current = false; intent.current += 1; request.current = null; unsubscribe(); };
  }, [makerspaceSlug, verifyExistingEmail, initialMode]);
  const finish = async () => {
    const owns = captureIntent();
    setFinishing(true);
    try { await onAuthenticated(); }
    catch (failure) { if (owns()) setError(authErrorMessage(failure, t`Unable to finish signing in. Try again.`)); }
    finally { if (owns()) setFinishing(false); }
  };
  const install = (access: string) => {
    installing.current = true;
    try { setAccessToken(access, "person"); }
    finally { installing.current = false; }
    verificationOwner.current = getSessionGeneration("person");
  };
  const signedIn = (result: PasswordLoginResponse) => {
    install(result.access);
    if (result.surface === "verification_only") {
      setVerificationOnly(true);
      setNotice(t`Enter the verification code sent to your email.`);
    } else {
      void finish();
    }
  };
  const passkey = usePasskeySignIn({ enabled: passkeysEnabled && mode === "login" && !pending && !mfaChallenge && !verificationOnly && !finishing, onSignedIn: signedIn });
  // A sign-in or sign-up the server answered with captcha_required: show the check, resend with its token.
  // The check resubmits whichever step asked for it: the sign-in/sign-up form or the verification resend.
  const captchaFor = useRef<"submit" | "resend">("submit");
  const captcha = useTurnstileGate(turnstileSiteKey, (token) => { void (captchaFor.current === "resend" ? verify(true, token) : submit(token)); });
  useLayoutEffect(() => {
    if (selfServeAccounts || mode !== "signup") return;
    intent.current += 1;
    request.current = null;
    setPassword(""); setMode("login"); setPending(false); setNotice("");
  }, [selfServeAccounts, mode]);
  const submit = async (captchaToken?: string) => {
    if (mode === "signup" && !selfServeAccounts) return;
    const owns = begin();
    if (!owns) return;
    setError("");
    setErrorCode(undefined);
    setNotice("");
    try {
      if (mode === "signup") {
        await publicV1Request("/auth/member-sign-up", {
          method: "POST",
          headers: tokenHeaders(captchaToken),
          body: JSON.stringify({ display_name: displayName, handle: username.trim().toLowerCase(), email, phone, password, website: "" }),
        });
        if (!owns()) return;
        captcha.reset();
        setPassword("");
        setMode("login");
        setNotice(t`We sent a 6-digit code to your email. Sign in, then type the code.`);
      } else {
        const passwordRequest = { username: email, password } satisfies PasswordLoginRequest;
        const result = await publicV1Request<PasswordLoginResponse | MfaChallenge>("/auth/login", {
          method: "POST",
          credentials: "include",
          headers: tokenHeaders(captchaToken),
          body: JSON.stringify(passwordRequest),
        });
        if (!owns()) return;
        captcha.reset();
        if (isMfaChallenge(result)) { setPassword(""); setMfaChallenge(result); return; }
        signedIn(result);
      }
    } catch (nextError) {
      if (!owns()) return;
      captchaFor.current = "submit";
      if (!captcha.catchError(nextError)) {
        setError(authErrorMessage(nextError, t`Unable to continue.`));
        setErrorCode(authErrorCode(nextError));
      }
    } finally {
      end(owns);
    }
  };
  const verify = async (resend: boolean, captchaToken?: string) => {
    if (!verificationOnly || verificationOwner.current !== getSessionGeneration("person")) return;
    const owns = begin();
    if (!owns) return;
    setError("");
    try {
      await staffRequest(`/auth/email-verification/${resend ? "resend" : "confirm"}`, {
        method: "POST", ...(resend ? { headers: tokenHeaders(captchaToken) } : { body: JSON.stringify({ code: verificationCode }) }),
      });
      if (!owns()) return;
      if (resend) { captcha.reset(); setNotice(t`If the details are valid, a verification email has been sent.`); }
      else void finish();
    } catch (nextError) {
      if (!owns()) return;
      captchaFor.current = "resend";
      if (!resend || !captcha.catchError(nextError)) setError(authErrorMessage(nextError, resend ? t`Unable to resend the code.` : t`Unable to verify email.`));
    } finally {
      end(owns);
    }
  };
  if (finishing) return <AuthStepCard embedded={embedded} eyebrow={eyebrow} state={{ status: "ready" }}
    media={{ icon: "ShieldCheck", tone: "accent" }} title={t`Signing you in`} body={t`Loading your account.`}
    primary={{ label: t`Signing you in…`, pending: true, pendingLabel: t`Signing you in…`, onClick: () => undefined }} />;
  if (mfaChallenge) return <MfaFlow embedded={embedded} eyebrow={eyebrow} extra={footer} challenge={mfaChallenge} turnstileSiteKey={turnstileSiteKey} onCancel={() => setMfaChallenge(undefined)}
    onComplete={(result) => { install(result.access); setMfaChallenge(undefined); if (result.surface === "verification_only") setVerificationOnly(true); else void finish(); }} />;
  if (phoneStep && phoneLogin) return <PhoneSignInStep embedded={embedded} eyebrow={eyebrow} turnstileSiteKey={turnstileSiteKey}
    onBack={() => setPhoneStep(false)} onMfaChallenge={challenge => { setPhoneStep(false); setMfaChallenge(challenge); }}
    onSignedIn={result => { setPhoneStep(false); signedIn(result); }} />;
  if (verificationOnly) return <AuthStepCard embedded={embedded} eyebrow={eyebrow} footer={footer} state={{ status: "ready" }}
    media={{ icon: "Info", tone: "accent" }} title={t`Verify your email`}
    body={<p>{verifyExistingEmail ? t`Verify your email before applying for membership.` : t`Enter the verification code sent to your email. This session can only verify the address until email ownership is confirmed.`}</p>}
    primary={{ label: t`Verify email`, pending, pendingLabel: t`Please wait…`, onClick: () => (document.getElementById("member-verify") as HTMLFormElement)?.requestSubmit() }}
    escape={{ label: verifyExistingEmail && !notice ? t`Send code` : t`Resend code`, disabled: pending, disabledReason: t`Wait for verification to finish.`, onClick: () => void verify(true) }}
    content={<form id="member-verify" className="grid gap-3" onSubmit={(event) => { event.preventDefault(); void verify(false); }}>
      <label className="grid gap-2 text-sm font-semibold" htmlFor="member-verification-code">{t`Verification code`}<input id="member-verification-code" className="desk-input w-full" inputMode="numeric" autoComplete="one-time-code"
          value={verificationCode} onChange={(event) => setVerificationCode(event.target.value)} disabled={pending} required />
      </label>
      {notice ? <LiveStatus className="text-sm text-success-ink">{notice}</LiveStatus> : null}
      {captcha.slot}
      {error ? <p className="text-sm text-danger" role="alert">{error}</p> : null}
    <button type="submit" disabled={pending} hidden aria-hidden="true" tabIndex={-1} />
    </form>} />;
  const title = mode === "login" ? loginTitle ?? t`Member sign in` : t`Create a member account`;
  const modeSwitch = selfServeAccounts ? { label: t`Account access`, value: mode, disabled: pending,
    options: [{ value: "login", label: t`Sign in` }, { value: "signup", label: t`Create account` }],
    onChange: (next: string) => { if (!request.current && next !== mode) { intent.current += 1; setMode(next as "login" | "signup"); setError(""); captcha.reset(); } } } : undefined;
  const passkeyButton = passkey.supported ? <PasskeySignInButton pending={passkey.pending} error={passkey.error} onClick={passkey.signIn} /> : null;
  const phoneButton = phoneLogin && mode === "login" ? <button type="button" className="desk-button min-h-11 w-full gap-2" onClick={() => setPhoneStep(true)}><Smartphone aria-hidden="true" size={20} />{t`Continue with phone`}</button> : null;
  const social = mode === "login" && !pending ? <>{passkeyButton}{phoneButton}<SocialSignInButtons key={`${makerspaceSlug}:${verifyExistingEmail}:${providerVersion}`} captureIntent={captureIntent} surface="member" onMfaChallenge={setMfaChallenge} email={email} makerspaceSlug={makerspaceSlug} onSuccess={(result) => {
    if (isMfaChallenge(result)) { setPassword(""); setMfaChallenge(result); return; }
    install(result.access); void finish();
  }} /></> : null;
  const legal = selfServeAccounts ? t`One account works at every makerspace you join.` : t`This space does not run self sign-up. Ask a staff member to add you.`;
  // UIUX-AUDIT-1.0.0 (UX-A): Enter in the Email field must not fire a password sign-in this space does not offer.
  const form = <form onSubmit={(event) => { event.preventDefault(); if (mode === "signup" || passwordLogin) void submit(); }}>
    <fieldset className="grid gap-4" disabled={pending}>
      <p className="text-sm text-muted">{mode === "signup" ? t`Use one global account across every makerspace you join. Borrowed at the desk before? Ask staff for an account link.`
        : passwordLogin ? t`Sign in to manage memberships, waivers, visits, and payments.`
        : t`This space signs members in through an identity provider.`}</p>
      {mode === "signup" ? <label className="grid gap-2 text-sm font-semibold" htmlFor="member-name">{t`Name`}<input id="member-name" className="desk-input w-full" autoComplete="name" value={displayName} onChange={(event) => setDisplayName(event.target.value)} required />
      </label> : null}
      <label className="grid gap-2 text-sm font-semibold" htmlFor="member-email">{t`Email`}<input id="member-email" className="desk-input w-full" type="email" autoComplete={mode === "login" && passkey.autofill ? "username webauthn" : "email"} value={email} onChange={(event) => setEmail(event.target.value)} required />
      </label>
      {passwordLogin || mode === "signup" ? <>
        <label className="text-sm font-semibold" htmlFor="member-password">{t`Password`}</label>
        <PasswordInput id="member-password" autoComplete={mode === "login" ? "current-password" : "new-password"}
          value={password} onChange={(event) => setPassword(event.target.value)} required />
        {mode === "signup" ? <PasswordStrength password={password} /> : <a className="inline-flex min-h-11 items-center justify-self-end text-sm font-semibold text-accent-ink underline underline-offset-2" href={`/reset-password?return=${encodeURIComponent(window.location.pathname + window.location.search)}`}>{t`Forgot password?`}</a>}
      </> : null}
      {mode === "signup" ? <UsernameField id="member-username" value={username} onChange={setUsername} onStatus={onUsernameStatus} seed={{ displayName, email }} /> : null}
      {mode === "signup" ? <label className="grid gap-2 text-sm font-semibold" htmlFor="member-phone">{t`Phone (optional)`}<input id="member-phone" className="desk-input w-full" type="tel" autoComplete="tel" value={phone} onChange={(event) => setPhone(event.target.value)} />
      </label> : null}
      {notice ? <LiveStatus className="text-sm text-success-ink">{notice}</LiveStatus> : null}
      {captcha.slot}
      {error ? <p className="text-sm text-danger" role="alert">{error}{errorCode === "password_breached" ? <> <a className="font-semibold underline" href="#member-password"
        onClick={(event) => { event.preventDefault(); document.getElementById("member-password")?.focus(); }}>{t`Choose another password`}</a></> : null}</p> : null}
      {passwordLogin || mode === "signup" ? <button className="desk-button-brand w-full" type="submit" disabled={pending || mode === "signup" && !usernameUsable(usernameStatus)}>
        {pending ? <><BoxArt size={16} mono />{t`Please wait…`}</> : mode === "login" ? t`Sign in` : t`Create account`}
      </button> : null}
    <button type="submit" disabled={pending} hidden aria-hidden="true" tabIndex={-1} />
    </fieldset>
    </form>;
  // Embedded in another page's card: the same controls under that page's own heading.
  if (embedded) return <section aria-label={title} className="grid min-w-0 gap-4">
    {context}
    {modeSwitch ? <SegmentedControl {...modeSwitch} fullWidth /> : null}
    <div className="grid gap-3 empty:hidden">{social}</div>
    <p className="flex items-center gap-3 text-center text-sm text-muted [:empty+&]:hidden">
      <span className="h-px flex-1 bg-line" />{t`or with email`}<span className="h-px flex-1 bg-line" /></p>
    {form}
    <p className="text-sm text-muted">{legal}</p>
    <LegalLinks space={makerspaceSlug} />
    {footer}
  </section>;
  return <AuthLayout state={{ status: "ready" }} eyebrow={eyebrow} title={title}
    brand={{ tenant: tenantBrand, showcase: <AuthShowcase /> }}
    modeSwitch={modeSwitch} social={social}
    legal={<div className="grid gap-4"><p>{legal}</p><LegalLinks space={makerspaceSlug} />{footer}</div>}
    form={context ? <div className="grid gap-4">{context}{form}</div> : form} />;
}
