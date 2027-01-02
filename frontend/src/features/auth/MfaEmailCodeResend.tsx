import { plural, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { MailCheck } from "lucide-react";
import { authErrorCode, authErrorMessage } from "../../lib/api/authErrorCopy";
import { tokenHeaders, useTurnstileGate } from "../../components/auth/useTurnstileGate";
import { resendLoginCode } from "./mfaApi";
import { BoxArt } from "../../components/BoxSpinner";

/**
 * "Send a new code" for an emailed sign-in code, with how many resends are left (S-B allows
 * two). Resending is a CAPTCHA route, so a `captcha_required` answer shows the check and
 * resends with its token.
 */
export function MfaEmailCodeResend({ challenge, initialResends = 2, turnstileSiteKey }: {
  challenge: string; initialResends?: number; turnstileSiteKey?: string;
}) {
  const [left, setLeft] = useState(initialResends);
  const [notice, setNotice] = useState("");
  const resend = useMutation({
    mutationFn: (token?: string) => resendLoginCode(challenge, tokenHeaders(token)),
    onSuccess: result => {
      const next = result.resends_left;
      setLeft(next);
      setNotice(next === 0 ? t`We sent a new code. That was the last resend.`
        : plural(next, { one: "We sent a new code. # resend left.", other: "We sent a new code. # resends left." }));
      captcha.reset();
    },
    onError: error => { if (!captcha.catchError(error)) { captcha.reset(); setNotice(""); } },
  });
  const captcha = useTurnstileGate(turnstileSiteKey, token => { if (!resend.isPending) resend.mutate(token); });
  const refused = authErrorCode(resend.error) === "login_code_invalid";
  const error = refused ? t`This code can no longer be sent. Start signing in again.`
    : resend.error && !captcha.slot ? authErrorMessage(resend.error, t`Couldn't send a new code. Try again.`) : "";
  return <div className="grid gap-3">
    <button type="button" className="desk-button min-h-11 gap-2" disabled={left <= 0 || resend.isPending || refused}
      aria-describedby="mfa-resend-left" onClick={() => resend.mutate(undefined)}>
      <MailCheck aria-hidden="true" size={20} />{resend.isPending ? <><BoxArt size={16} mono />{t`Sending…`}</> : t`Send a new code`}
    </button>
    <p id="mfa-resend-left" className="text-sm text-muted">
      {refused ? null : left > 0 ? plural(left, { one: "# resend left.", other: "# resends left." }) : t`No resends left. Restart sign-in to get a new code.`}</p>
    {captcha.slot}
    <p role="status" aria-live="polite" className="text-sm text-ink empty:sr-only">{notice}</p>
    {error ? <p role="alert" className="text-sm text-danger">{error}</p> : null}
  </div>;
}
