import { t } from "@lingui/core/macro";

/**
 * line-web-03-r2 F8 (decision 2097): where re-authentication asks for an authenticator code it also
 * takes one unused recovery code (20 hex characters, `mfa_crypto.RECOVERY_CODE_PATTERN` on the
 * server), which the server spends once. Shared by every re-auth dialog so the switch reads the same.
 */
export const codeInputProps = (recovery: boolean) => recovery
  ? { autoComplete: "off", autoCapitalize: "off", spellCheck: false, maxLength: 24 }
  : { inputMode: "numeric" as const, autoComplete: "one-time-code", maxLength: 6 };

/** A recovery code as the server stores it: spaces and hyphens a person typed are dropped, lower case. */
export const submittedCode = (code: string, recovery: boolean) => recovery ? code.replace(/[\s-]/g, "").toLowerCase() : code;

export function RecoveryCodeSwitch({ recovery, disabled, onChange }: { recovery: boolean; disabled?: boolean; onChange: (recovery: boolean) => void }) {
  return <button type="button" className="desk-button-ghost min-h-11 justify-start" disabled={disabled} onClick={() => onChange(!recovery)}>
    {recovery ? t`Use an authenticator code instead` : t`Use a recovery code instead`}
  </button>;
}
