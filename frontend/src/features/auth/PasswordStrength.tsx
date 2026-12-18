import { t } from "@lingui/core/macro";
import { useEffect, useState } from "react";
import { ProgressBar } from "../../components/ui";

/** Guidance mirrors the existing eight-character floor; the server owns password policy. */
export function PasswordStrength({ password }: { password: string }) {
  const checks = [password.length >= 8, password.length >= 12, /[0-9]/.test(password) && /[^a-zA-Z0-9]/.test(password)];
  const labels = [t`At least 8 characters`, t`12 or more characters is stronger`, t`Add a number and symbol for strength`];
  const met = checks.filter(Boolean).length;
  const [announced, setAnnounced] = useState<number>();
  useEffect(() => {
    const timer = window.setTimeout(() => setAnnounced(met), 450);
    return () => window.clearTimeout(timer);
  }, [met]);
  const total = checks.length;
  return <div className="grid gap-2 text-sm text-muted">
    <span role="status" className="sr-only">{announced === undefined ? "" : t`${announced} of ${total} checks met`}</span>
    <ProgressBar value={met / total} label={t`Password strength`} />
    <ul className="grid gap-1">{labels.map((label, index) => <li key={label} className="flex items-start gap-2">
      <span aria-hidden="true">{checks[index] ? "✓" : "·"}</span><span>{label}<span className="sr-only"> {checks[index] ? t`Met` : t`Not met`}</span></span>
    </li>)}</ul>
  </div>;
}
