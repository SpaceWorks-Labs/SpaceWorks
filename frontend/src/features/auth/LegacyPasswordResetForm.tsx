import { t } from "@lingui/core/macro";
import { useState } from "react";
import { CenteredCardLayout } from "../../components/layouts";
import { NewPasswordFields } from "./NewPasswordFields";
import { confirmationFailure, confirmLegacyPasswordReset } from "./passwordRecovery";

export function LegacyPasswordResetForm({ uid, token, signInHref = "/member" }: { uid: string; token: string; signInHref?: string }) {
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [passwordError, setPasswordError] = useState("");
  const [updated, setUpdated] = useState(false);
  const canSubmit = newPassword.length >= 8
    && newPassword === confirmPassword
    && !pending;
  const submit = async () => {
    setPending(true);
    setError("");
    setPasswordError("");
    try {
      await confirmLegacyPasswordReset({ uid, token, new_password: newPassword });
      setUpdated(true);
    } catch (error) {
      const failure = confirmationFailure(error);
      setError(failure.general);
      setPasswordError(failure.password);
    } finally {
      setPending(false);
    }
  };
  return <CenteredCardLayout state={{ status: "ready" }} eyebrow={t`Account access`}
    media={{ icon: updated ? "Check" : "KeyRound", tone: updated ? "success" : "accent" }}
    title={updated ? t`Password updated` : t`Set a new password`}
    body={updated ? t`Your password has been updated. You can now sign in.` : t`Choose a new password for your Space Works account.`}
    primary={updated ? { label: t`Go to sign in`, href: signInHref } : {
      label: t`Update password`, pending, pendingLabel: t`Updating…`, disabled: !canSubmit,
      disabledReason: t`Enter matching passwords with at least 8 characters.`,
      onClick: () => (document.getElementById("legacy-reset-form") as HTMLFormElement)?.requestSubmit(),
    }} content={!updated ? <form id="legacy-reset-form" onSubmit={(event) => { event.preventDefault(); if (canSubmit) void submit(); }}>
      <NewPasswordFields idPrefix="legacy-reset" newPassword={newPassword} confirmPassword={confirmPassword}
        passwordError={passwordError} onNewPasswordChange={(value) => { setNewPassword(value); setPasswordError(""); }}
        onConfirmPasswordChange={setConfirmPassword} />
      {error ? <p className="mt-3 text-sm text-danger" role="alert">{error}</p> : null}
    <button type="submit" disabled={!canSubmit} hidden aria-hidden="true" tabIndex={-1} />
    </form> : undefined} />;
}
