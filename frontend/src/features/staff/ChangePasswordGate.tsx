import { t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { staffRequest } from "../../lib/api";
import { CenteredCardLayout } from "../../components/layouts";
import { PasswordStrength } from "../auth/PasswordStrength";
import { PasswordInput } from "../auth/PasswordInput";
import { ErrorText } from "../../components/ui";
import { isRetryable, placeFieldErrors } from "../../lib/api/errors";
type ChangePasswordGateProps = {
  username: string;
  onChanged: () => void;
  onSignOut: () => void;
};
// Shown after login when the account still carries must_change_password (the
// generated first-run credential). It blocks the console until the password is rotated.

export function ChangePasswordGate({ username, onChanged, onSignOut }: ChangePasswordGateProps) {
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const mutation = useMutation({
    mutationFn: () =>
      staffRequest("/auth/change-password", {
        method: "POST",
        body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
      }),
    onSuccess: onChanged,
  });
  const mismatch = confirm.length > 0 && newPassword !== confirm;
  const canSubmit =
    currentPassword.length > 0 && newPassword.length > 0 && confirm === newPassword && !mismatch && !mutation.isPending;
  const submit = () => { if (canSubmit) mutation.mutate(); };
  const errors = placeFieldErrors(mutation.error, ["current_password", "new_password"]);
  const currentError = errors.on("current_password");
  const newError = errors.on("new_password");
  return (
    <CenteredCardLayout state={{ status: "ready" }} media={{ icon: "Lock", tone: "accent" }}
      eyebrow={t`Security`} title={t`Set a new password`} body={<p><strong>{username}</strong> {t` is using a temporary password. Choose your own to continue.`}</p>}
      primary={{ label: t`Update password`, pending: mutation.isPending, pendingLabel: t`Updating…`, disabled: !canSubmit, disabledReason: t`Enter matching passwords to continue.`, onClick: () => (document.getElementById("change-password-form") as HTMLFormElement)?.requestSubmit() }}
      escape={{ label: t`Sign out`, onClick: onSignOut }} content={
      <form
        id="change-password-form" className="grid gap-1"
        onSubmit={(event) => {
          event.preventDefault();
          submit();
        }}
      >
        <input
          aria-label={t`Username`}
          className="sr-only"
          type="text"
          autoComplete="username"
          value={username}
          readOnly
          tabIndex={-1}
          aria-hidden="true"
        />
        <label className="mt-5 block text-sm font-semibold" htmlFor="change-current-password">{t`Current password`}</label>
        <div className="mt-1"><PasswordInput
          className="w-full"
          id="change-current-password"
          autoComplete="current-password"
          value={currentPassword}
          aria-invalid={Boolean(currentError)}
          aria-describedby={currentError ? "change-current-password-error" : undefined}
          onChange={(e) => setCurrentPassword(e.target.value)}
        /></div>
        {currentError ? <p id="change-current-password-error" className="text-sm text-danger">{currentError}</p> : null}
        <label className="mt-3 block text-sm font-semibold" htmlFor="change-new-password">{t`New password`}</label>
        <div className="mt-1"><PasswordInput
          className="w-full"
          id="change-new-password"
          autoComplete="new-password"
          value={newPassword}
          aria-invalid={Boolean(newError)}
          aria-describedby={newError ? "change-new-password-error" : undefined}
          onChange={(e) => setNewPassword(e.target.value)}
        /></div>
        {newError ? <p id="change-new-password-error" className="text-sm text-danger">{newError}</p> : null}
        <PasswordStrength password={newPassword} />
        <label className="mt-3 block text-sm font-semibold" htmlFor="change-confirm-password">{t`Confirm new password`}</label>
        <div className="mt-1"><PasswordInput
          className="w-full"
          id="change-confirm-password"
          autoComplete="new-password"
          value={confirm}
          onChange={(e) => setConfirm(e.target.value)}
          aria-invalid={mismatch}
          aria-describedby={mismatch ? "change-confirm-error" : undefined}
        /></div>
        {/* UX-PRO A5: the mismatch is tied to the confirm field, and every password can be revealed. */}
        {mismatch ? <p id="change-confirm-error" className="mt-3 text-sm text-danger">{t`Passwords do not match.`}</p> : null}
        {errors.general ? <ErrorText message={errors.general} onRetry={canSubmit && isRetryable(mutation.error) ? submit : undefined} /> : null}
      <button type="submit" disabled={!canSubmit} hidden aria-hidden="true" tabIndex={-1} />
    </form>
    } />
  );
}
