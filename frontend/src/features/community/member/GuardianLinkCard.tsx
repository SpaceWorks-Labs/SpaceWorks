import { t } from "@lingui/core/macro";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { ErrorText } from "../../../components/ui";
import { StructuredApiError, isRetryable } from "../../../lib/api/errors";
import { guestErrorText } from "../../guestPasses/api";
import { communityKeys, communityMemberApi } from "../api";
import { forgetGuardianLink, usePendingGuardianLink } from "./guardianLink";

/** Opened from the e-mailed guardian link: connect this account, then the consent can be read and signed (screens-07 r2 F1). */
export function GuardianLinkCard({ makerspaceId }: { makerspaceId: number }) {
  const client = useQueryClient();
  const token = usePendingGuardianLink();
  const connect = useMutation({
    mutationFn: (value: string) => communityMemberApi.claimGuardian(makerspaceId, value),
    onSuccess: (page) => { client.setQueryData(communityKeys.guardian(makerspaceId), page); forgetGuardianLink(); },
  });
  if (!token) return null;
  // A damaged link says nothing about this space, so the server answers it like a space that does not exist.
  const damaged = connect.error instanceof StructuredApiError && connect.error.code === "not_found";
  const problem = damaged ? t`This link is invalid or has expired. Ask the space for a new one.` : guestErrorText(connect.error);
  return <section aria-labelledby="guardian-link-title" className="desk-panel grid gap-3 p-5">
    <h2 id="guardian-link-title" className="title-panel">{t`This space named you as a guardian`}</h2>
    <p className="text-sm text-muted">{t`Continue with the account whose e-mail address got the link. You read the consent before you sign it.`}</p>
    <p className="text-sm text-ink">{t`Are you the parent or guardian of a child who uses this space? If not, choose "Not now". The link may have come to you by mistake.`}</p>
    {connect.error ? <ErrorText message={problem} onRetry={isRetryable(connect.error) ? () => connect.mutate(token) : undefined} /> : null}
    <div className="flex flex-wrap gap-2">
      <button type="button" className="desk-button-brand min-h-11" disabled={connect.isPending} onClick={() => connect.mutate(token)}>
        {connect.isPending ? t`Connecting…` : t`Continue as guardian`}</button>
      <button type="button" className="desk-button-ghost min-h-11" disabled={connect.isPending} onClick={forgetGuardianLink}>{t`Not now`}</button>
    </div>
  </section>;
}
