import { t } from "@lingui/core/macro";
import { useState } from "react";
import { PasswordInput } from "./PasswordInput";
import { PasswordStrength } from "./PasswordStrength";

/**
 * New password + confirmation. UX-PRO A4: a field's error appears only after the person has left
 * it once (then it follows their typing), and it is tied to the field with aria-describedby and
 * aria-invalid instead of an interrupting alert on every keystroke. Both fields can be revealed.
 */
export function NewPasswordFields({
  idPrefix,
  newPassword,
  confirmPassword,
  passwordError,
  onNewPasswordChange,
  onConfirmPasswordChange,
}: {
  idPrefix: string;
  newPassword: string;
  confirmPassword: string;
  passwordError?: string;
  onNewPasswordChange: (value: string) => void;
  onConfirmPasswordChange: (value: string) => void;
}) {
  const [touched, setTouched] = useState({ password: false, confirm: false });
  const tooShort = touched.password && newPassword.length > 0 && newPassword.length < 8;
  const passwordProblem = passwordError || (tooShort ? t`Password must be at least 8 characters.` : "");
  const mismatch = touched.confirm && confirmPassword.length > 0 && newPassword !== confirmPassword;

  return (
    <>
      <label className="mt-3 block text-sm font-semibold" htmlFor={`${idPrefix}-password`}>
        {t`New password`}</label>
      <div className="mt-1">
        <PasswordInput
          id={`${idPrefix}-password`}
          className="w-full"
          autoComplete="new-password"
          value={newPassword}
          aria-describedby={passwordProblem ? `${idPrefix}-password-error` : undefined}
          aria-invalid={Boolean(passwordProblem)}
          onBlur={() => setTouched((value) => ({ ...value, password: true }))}
          onChange={(event) => onNewPasswordChange(event.target.value)}
        />
      </div>
      <PasswordStrength password={newPassword} />
      {passwordProblem ? (
        <p id={`${idPrefix}-password-error`} className="mt-2 text-sm text-danger" role={passwordError ? "alert" : undefined}>
          {passwordProblem}</p>
      ) : null}

      <label className="mt-3 block text-sm font-semibold" htmlFor={`${idPrefix}-confirm`}>
        {t`Confirm password`}</label>
      <div className="mt-1">
        <PasswordInput
          id={`${idPrefix}-confirm`}
          className="w-full"
          autoComplete="new-password"
          value={confirmPassword}
          aria-describedby={mismatch ? `${idPrefix}-confirm-error` : undefined}
          aria-invalid={mismatch}
          onBlur={() => setTouched((value) => ({ ...value, confirm: true }))}
          onChange={(event) => onConfirmPasswordChange(event.target.value)}
        />
      </div>
      {mismatch ? (
        <p id={`${idPrefix}-confirm-error`} className="mt-2 text-sm text-danger">
          {t`Passwords do not match.`}</p>
      ) : null}
    </>
  );
}
