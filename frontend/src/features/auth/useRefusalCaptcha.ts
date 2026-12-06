import { useEffect, useRef, useState } from "react";
import { useTurnstileGate } from "../../components/auth/useTurnstileGate";
import { captchaChallenge } from "../../lib/api/authErrorCopy";

/**
 * UIUX-AUDIT-1.0.0 (UX-A): the CAPTCHA step for a screen that does not read `/config` up front (password
 * recovery, restore by phone). The server only sends `turnstile_site_key` with a `captcha_required` refusal
 * when the deployment has Turnstile keys, so that key stands in for the configured one: the shared gate's
 * rule (no deployment key, no widget code) is unchanged.
 */
export function useRefusalCaptcha(onToken: (token: string) => void) {
  const [siteKey, setSiteKey] = useState<string>();
  const [waiting, setWaiting] = useState<unknown>(null);
  const gate = useTurnstileGate(siteKey, onToken);
  const gateRef = useRef(gate);
  gateRef.current = gate;
  useEffect(() => {
    if (waiting && siteKey) { gateRef.current.catchError(waiting); setWaiting(null); }
  }, [waiting, siteKey]);
  return {
    slot: gate.slot,
    reset: gate.reset,
    /** True when the refusal asked for the check (the check then appears and calls `onToken`). */
    catchError(error: unknown) {
      if (gate.catchError(error)) return true;
      const key = captchaChallenge(error)?.siteKey;
      if (!key) return false;
      setSiteKey(key);
      setWaiting(error);
      return true;
    },
  };
}
