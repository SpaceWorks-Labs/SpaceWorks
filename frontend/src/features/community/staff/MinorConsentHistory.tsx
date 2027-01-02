import { t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ConfirmDialog, ErrorText, StatusPill } from "../../../components/ui";
import { isRetryable } from "../../../lib/api/errors";
import { formatDate, formatDateTime } from "../../../lib/format";
import { guestErrorText } from "../../guestPasses/api";
import { communityKeys, communityStaffApi, type ConsentHistoryRow } from "../api";
import { LogoLoader } from "../../../components/LogoLoader";

const methodLabel = (method: string) => ({
  guardian_account: t`Signed in the guardian's account`, staff_recorded: t`Recorded at the desk`,
} as Record<string, string>)[method] ?? method;

// Every message below names its placeholders, so the catalogue carries `{until}`, never `{0}` (line-web-02-r2 F7, P2-F21).
function rowState({ revoked_at, is_live, valid_until }: ConsentHistoryRow) {
  if (revoked_at) {
    const revoked = formatDate(revoked_at);
    return <StatusPill tone="danger" label={t`Revoked ${revoked}`} />;
  }
  const until = formatDate(valid_until);
  if (is_live) return <StatusPill tone="success" label={t`Live until ${until}`} />;
  return <StatusPill label={t`Expired ${until}`} />;
}

function versionText({ terms_version: version, method: code }: ConsentHistoryRow) {
  const method = methodLabel(code);
  return t`Version ${version} · ${method}`;
}

function signedText({ signer, signed_at, recorded_by_name: recorder }: ConsentHistoryRow) {
  const signed = formatDateTime(signed_at);
  if (signer) return recorder ? t`Signed by ${signer}, ${signed} · recorded by ${recorder}` : t`Signed by ${signer}, ${signed}`;
  return recorder ? t`Signed ${signed} · recorded by ${recorder}` : t`Signed ${signed}`;
}

const revokedByText = (name: string) => t`Revoked by ${name}`;

/**
 * Every guardian consent of one minor, newest first (decision 223 k, 1.0.0). Any consent that is
 * still live can be revoked here — including an OLDER one the list row's "current consent" hides.
 */
export function MinorConsentHistory({ makerspaceId, profileId }: { makerspaceId: number; profileId: number }) {
  const client = useQueryClient();
  const [confirming, setConfirming] = useState<ConsentHistoryRow | null>(null);
  const history = useQuery({ queryKey: communityKeys.consents(makerspaceId, profileId), queryFn: () => communityStaffApi.consents(makerspaceId, profileId) });
  const revoke = useMutation({
    mutationFn: (consentId: number) => communityStaffApi.revokeConsent(makerspaceId, consentId),
    onSuccess: () => { setConfirming(null); void client.invalidateQueries({ queryKey: communityKeys.all(makerspaceId) }); },
  });
  const rows = [...(history.isError ? [] : history.data ?? [])].sort((a, b) => b.signed_at.localeCompare(a.signed_at) || b.id - a.id);
  return <section aria-label={t`Consent history`} className="grid w-full gap-2 border-t border-line pt-3">
    {history.isLoading ? <LogoLoader label={t`Loading consent history…`} size={48} className="min-h-16 py-3" /> : null}
    {history.isError ? <ErrorText message={guestErrorText(history.error)}
      onRetry={isRetryable(history.error) ? () => void history.refetch() : undefined} /> : null}
    {history.isSuccess && !rows.length ? <p className="text-sm text-muted">{t`No consent has been signed yet.`}</p> : null}
    <ul className="grid gap-2">
      {rows.map((row) => <li key={row.id} className="flex flex-wrap items-start gap-3 rounded-xl border border-line p-3">
        <div className="min-w-0 flex-1 basis-56 text-sm">
          <p className="font-semibold text-ink">{versionText(row)}</p>
          <p className="text-muted [overflow-wrap:anywhere]">{signedText(row)}</p>
          {row.revoked_at && row.revoked_by_name ? <p className="text-muted">{revokedByText(row.revoked_by_name)}</p> : null}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {rowState(row)}
          {row.is_live ? <button type="button" className="desk-button-ghost min-h-11" disabled={revoke.isPending}
            onClick={() => setConfirming(row)}>{t`Revoke`}</button> : null}
        </div>
      </li>)}
    </ul>
    <ConfirmDialog open={history.isSuccess && Boolean(confirming)} tone="danger" title={t`Revoke this consent?`} confirmLabel={revoke.error && isRetryable(revoke.error) ? t`Retry` : t`Revoke consent`} pending={revoke.isPending} error={revoke.error}
      message={t`The minor is refused again until a guardian signs a new consent. The revoked consent stays in the history.`}
      onCancel={() => { revoke.reset(); setConfirming(null); }} onConfirm={() => { if (confirming) revoke.mutate(confirming.id); }} />
  </section>;
}
