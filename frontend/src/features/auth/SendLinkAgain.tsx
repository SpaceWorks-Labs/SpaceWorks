import { t } from "@lingui/core/macro";
import { useState } from "react";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { authErrorMessage } from "../../lib/api/authErrorCopy";
import { resendSignInLink } from "./notMeApi";

/** Another one-time sign-in link for a used alert; the server ends the last one and caps the count. */
export function SendLinkAgain({ token }: { token: string }) {
  const [pending, setPending] = useState(false);
  const [more, setMore] = useState(true);
  const [status, setStatus] = useState("");
  const send = async () => {
    setPending(true); setStatus("");
    try {
      const answer = await resendSignInLink(token);
      setMore(answer.can_resend);
      setStatus(answer.sign_in_link === "sent"
        ? t({ id: "auth.notMe.sentAgain", message: "We sent a new link. Earlier links no longer work." })
        : t({ id: "auth.notMe.sendAgainFailed", message: "We couldn't send the email. Try again in a few minutes." }));
    } catch (failure) {
      setStatus(authErrorMessage(failure, t`We couldn't sign you in just now. Try again.`));
    }
    setPending(false);
  };
  return <div className="grid gap-2">
    {more ? <button type="button" className="desk-button min-h-11" disabled={pending} onClick={() => void send()}>
      {t({ id: "auth.notMe.sendAgain", message: "Send the link again" })}</button> : null}
    <LiveStatus as="p" className="text-sm text-muted">{status}</LiveStatus>
  </div>;
}
