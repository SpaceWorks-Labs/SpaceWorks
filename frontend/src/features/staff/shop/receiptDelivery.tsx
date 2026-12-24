import { ph, t } from "@lingui/core/macro";

import { LiveStatus } from "../../../components/ui/LiveStatus";

/** What the server says happened to a receipt mail (decision 2224). */
export type ReceiptDelivery = { sent: boolean; reason: string; sent_at?: string };

export function mailFailureReason(reason: string): string {
  if (reason === "email_off") return t`Email is switched off for this space.`;
  if (reason === "address_blocked") return t`Earlier mail to this address bounced or was reported, so it is blocked.`;
  if (reason === "limit_reached") return t`The email limit for this space has been reached.`;
  if (reason === "opted_out") return t`This person has turned these emails off.`;
  return t`The mail could not be handed over. Try again.`;
}

function alreadySent(sentAt?: string) {
  const sentTime = sentAt ? new Date(sentAt).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "";
  return t`The receipt was already sent to this address at ${ph({ sentTime })}. Wait a few minutes to send it again.`;
}

export function ReceiptOutcome({ result }: { result?: ReceiptDelivery }) {
  const reason = result && !result.sent ? mailFailureReason(result.reason) : "";
  return <LiveStatus className={result && !result.sent ? "text-sm text-danger" : "text-sm text-muted"}>
    {!result ? "" : result.sent ? t`Receipt sent.` : result.reason === "already_sent" ? alreadySent(result.sent_at) : t`The receipt was not sent: ${ph({ reason })}`}
  </LiveStatus>;
}
