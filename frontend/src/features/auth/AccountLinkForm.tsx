import { t } from "@lingui/core/macro";
import { useState } from "react";
import { CenteredCardLayout } from "../../components/layouts";
import { StructuredApiError } from "../../lib/api/errors";
import { publicV1Request } from "../../lib/api";
import { NewPasswordFields } from "./NewPasswordFields";
import { confirmationFailure } from "./passwordRecovery";

/** The link mailed to a walk-in by the desk (decision 2136): `#account=<token>`. */
export const ACCOUNT_LINK_PREFIX = "#account=";

function failure(error: unknown) {
  if (error instanceof StructuredApiError && error.code === "account_link_invalid") {
    return { password: "", general: t`This link has been used or is no longer valid. Ask the space to send a new one.` };
  }
  if (error instanceof StructuredApiError && error.code === "account_link_address_taken") {
    return { password: "", general: t`This e-mail address already has an account. Sign in with it. Your desk loans stay on the space's record; ask the desk about them.` };
  }
  if (error instanceof StructuredApiError && error.code === "account_link_password_off") {
    return { password: "", general: t`Password sign-in is turned off here, so this link cannot make an account. Ask the desk about your loans.` };
  }
  return confirmationFailure(error);
}

/** persona-fx-borrowers F7: choosing a password makes the walk-in's desk record their own account. */
export function AccountLinkForm({ token, signInHref = "/member" }: { token: string; signInHref?: string }) {
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [passwordError, setPasswordError] = useState("");
  const [done, setDone] = useState(false);
  const canSubmit = newPassword.length >= 8 && newPassword === confirmPassword && !pending;
  const submit = async () => {
    setPending(true);
    setError("");
    setPasswordError("");
    try {
      await publicV1Request<void>("/auth/reset-password", { method: "POST", body: JSON.stringify({ account_link: token, new_password: newPassword }) });
      setDone(true);
    } catch (caught) {
      const refused = failure(caught);
      setError(refused.general);
      setPasswordError(refused.password);
    } finally {
      setPending(false);
    }
  };
  return <CenteredCardLayout state={{ status: "ready" }} eyebrow={t`Account access`}
    media={{ icon: done ? "Check" : "KeyRound", tone: done ? "success" : "accent" }}
    title={done ? t`Your account is ready` : t`Make your account`}
    body={done ? t`Sign in with your e-mail address and the password you just chose. Your loans from the desk are there.`
      : t`Choose a password. Your loans from the desk stay with you in the new account.`}
    primary={done ? { label: t`Go to sign in`, href: signInHref } : {
      label: t`Make my account`, pending, pendingLabel: t`Saving…`, disabled: !canSubmit,
      disabledReason: t`Enter matching passwords with at least 8 characters.`,
      onClick: () => (document.getElementById("account-link-form") as HTMLFormElement)?.requestSubmit(),
    }} content={!done ? <form id="account-link-form" onSubmit={(event) => { event.preventDefault(); if (canSubmit) void submit(); }}>
      <NewPasswordFields idPrefix="account-link" newPassword={newPassword} confirmPassword={confirmPassword}
        passwordError={passwordError} onNewPasswordChange={(value) => { setNewPassword(value); setPasswordError(""); }}
        onConfirmPasswordChange={setConfirmPassword} />
      {error ? <p className="mt-3 text-sm text-danger" role="alert">{error}</p> : null}
      <button type="submit" disabled={!canSubmit} hidden aria-hidden="true" tabIndex={-1} />
    </form> : undefined} />;
}
