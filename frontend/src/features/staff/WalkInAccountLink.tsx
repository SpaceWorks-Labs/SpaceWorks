import { ph, t } from "@lingui/core/macro";
import { useMutation } from "@tanstack/react-query";

import { SettingsRow } from "../../components/ui";
import { LiveStatus } from "../../components/ui/LiveStatus";
import type { WalkInAccountLink as Sent } from "../../generated/api";
import { staffRequest } from "../../lib/api";
import { StructuredApiError } from "../../lib/api/errors";

function refusal(error: unknown) {
  if (error instanceof StructuredApiError && error.code === "account_link_limit") {
    return t`The link was sent several times today. Check the e-mail address, or try again tomorrow.`;
  }
  if (error instanceof StructuredApiError && error.code === "account_link_not_possible") {
    return t`An account link goes only to a walk-in whose record is active and has an e-mail address. The platform administrator can change both.`;
  }
  if (error instanceof StructuredApiError && error.code === "account_link_password_off") {
    return t`Password sign-in is turned off here, so an account link would not work.`;
  }
  return t`The link could not be sent. Try again.`;
}

/**
 * persona-fx-borrowers F7 (decision 2136): a walk-in cannot sign up with the address the desk recorded, so staff
 * mail them a single-use link that makes the same person record their own account, loans and all. Leave `email` out
 * where the desk is not told the address.
 */
export function WalkInAccountLink({ makerspaceId, userId, email }: { makerspaceId: number; userId: number; email?: string }) {
  const send = useMutation({
    mutationFn: () => staffRequest<Sent>(`/admin/makerspaces/${makerspaceId}/walk-in-members/${userId}/account-link`, { method: "POST" }),
  });
  const result = send.data
    ? send.data.account_link_sent
      ? email ? t`Link sent to ${ph({ email })}. It works once, for 72 hours.` : t`Link sent to the address on file. It works once, for 72 hours.`
      : t`The space's e-mail is not working, so no link went out.`
    : send.error ? refusal(send.error) : "";
  return <SettingsRow label={t`Own account`} helper={t`Mail them a link to choose a password. Their loans stay with them.`}>
    <div className="grid gap-2">
      <button type="button" className="desk-button min-h-11" disabled={send.isPending} onClick={() => send.mutate()}>
        {send.isPending ? t`Sending…` : t`Send account link`}</button>
      {result ? <LiveStatus className={send.error || send.data?.account_link_sent === false ? "text-sm text-danger" : "text-sm text-muted"}>{result}</LiveStatus> : null}
    </div>
  </SettingsRow>;
}
