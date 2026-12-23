import { LogoLoader } from "../../components/LogoLoader";
import { Trans } from "@lingui/react/macro";
import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ConfirmDialog, EmptyState, ErrorText, ListRow, RelativeTime } from "../../components/ui";
import { staffRequest } from "../../lib/api";
import { authErrorMessage } from "../../lib/api/authErrorCopy";
import { LinkSignInProviders } from "./LinkSignInProviders";
import { isRetryable } from "../../lib/api/errors";
import type { SocialConfig } from "./socialSdk";

import type { SocialIdentity } from "../../generated/api";
import { LiveStatus } from "../../components/ui/LiveStatus";
export type { SocialIdentity } from "../../generated/api";

const key = ["auth", "social-identities"] as const;
export function signInProviderName(provider: string, config?: SocialConfig) {
  if (provider === "google") return t`Google`;
  if (provider === "apple") return t`Apple`;
  if (provider === "github") return t`GitHub`;
  const oidc = provider.startsWith("oidc:") ? config?.[provider as `oidc:${string}`] : undefined;
  return oidc?.display_name || provider.replace(/^oidc[:_-]?/, "").replace(/[-_]/g, " ");
}

/**
 * Sign-in providers linked to this person's account (`GET/DELETE auth/social/providers`).
 * Unlinking only stops that provider signing in; the server refuses removing the last way in.
 * Linking (`POST`) is offered for browser-configured providers not linked yet (LinkSignInProviders).
 */
export function LinkedSignInList() {
  const client = useQueryClient();
  const [removing, setRemoving] = useState<SocialIdentity>();
  const [notice, setNotice] = useState("");
  const query = useQuery({ queryKey: key, retry: false, queryFn: () => staffRequest<SocialIdentity[]>("/auth/social/providers") });
  const unlink = useMutation({
    mutationFn: (provider: string) => staffRequest<void>(`/auth/social/providers/${encodeURIComponent(provider)}`, { method: "DELETE" }),
    onSuccess: (_data, provider) => { setRemoving(undefined); setNotice(t`${ph({ signInProviderName: signInProviderName(provider) })} is no longer linked.`); void client.invalidateQueries({ queryKey: key }); },
    onError: () => setRemoving(undefined),
  });
  if (query.isLoading) return <LogoLoader label={t`Loading linked accounts…`} size={48} className="min-h-16 py-3" />;
  if (query.error) return <ErrorText message={authErrorMessage(query.error, t`Couldn't load your linked accounts. Try again.`)} onRetry={isRetryable(query.error) ? () => void query.refetch() : undefined} />;
  const rows = query.data ?? [];
  return <div className="grid gap-4">
    <p className="text-sm text-muted">{t`Accounts you can sign in with besides your email. Unlink any you no longer use.`}</p>
    {rows.length ? <ul className="grid gap-3">{rows.map(row => <li key={row.provider}><ListRow title={signInProviderName(row.provider)}
      identity={{ kind: "icon", icon: "KeyRound", tone: "neutral" }}
      meta={<Trans>Linked <RelativeTime date={row.created_at} /></Trans>}
      right={<button type="button" className="desk-button min-h-11" disabled={unlink.isPending} aria-label={t`Unlink ${ph({ signInProviderName: signInProviderName(row.provider) })}`}
        onClick={() => setRemoving(row)}>{t`Unlink`}</button>} /></li>)}</ul>
      : <EmptyState message={t`No sign-in accounts are linked.`} />}
    <LinkSignInProviders linked={rows.map(row => row.provider)} onLinked={row => {
      setNotice(t`${ph({ signInProviderName: signInProviderName(row.provider) })} is now linked.`); void client.invalidateQueries({ queryKey: key }); }} />
    {notice ? <LiveStatus className="text-sm">{notice}</LiveStatus> : null}
    {unlink.error ? <ErrorText message={authErrorMessage(unlink.error, t`Couldn't unlink that account. Try again.`)} /> : null}
    {removing ? <ConfirmDialog open title={t`Unlink ${ph({ signInProviderName: signInProviderName(removing.provider) })}?`} tone="danger" confirmLabel={t`Unlink`}
      message={t`You won't be able to sign in with ${ph({ signInProviderName: signInProviderName(removing.provider) })} until you link it again.`}
      pending={unlink.isPending} onCancel={() => setRemoving(undefined)} onConfirm={() => unlink.mutate(removing.provider)} /> : null}
  </div>;
}
