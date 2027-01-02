import { formatLocale } from "../../lib/format";
import { ph, t } from "@lingui/core/macro";
import { useState } from "react";

import { ConfirmDialog, ErrorBlock, StatusPill } from "../../components/ui";
import { channelLabel } from "./channelCatalog";
import { useEndpoints, useRevokeEndpoint, type ChannelKey, type Endpoint } from "./channelsApi";
import { ConnectChannel } from "./ConnectChannel";
import { LogoLoader } from "../../components/LogoLoader";
import { isRetryable } from "../../lib/api/errors";

/** The person's own connections, one row per channel the space enabled for personal delivery. */
export function PersonalChannels({ makerspaceId, channels, member = false }: {
  makerspaceId: number; channels: readonly ChannelKey[]; member?: boolean;
}) {
  const endpoints = useEndpoints(makerspaceId, member);
  const revoke = useRevokeEndpoint(makerspaceId, member);
  const [disconnecting, setDisconnecting] = useState<{ makerspaceId: number; endpoint: Endpoint } | null>(null);
  const selected = disconnecting?.makerspaceId === makerspaceId ? disconnecting.endpoint : null;
  const [connecting, setConnecting] = useState<ChannelKey | null>(null);
  if (endpoints.isLoading) return <LogoLoader label={t`Loading your channels…`} size={48} className="min-h-16 py-3" />;
  if (endpoints.error) return <ErrorBlock error={endpoints.error} onRetry={isRetryable(endpoints.error) ? () => { void endpoints.refetch(); } : undefined} />;
  if (!channels.length) return <p className="text-sm text-muted">{t`This space has not turned on any chat channels for personal messages yet.`}</p>;
  const live = new Map<ChannelKey, Endpoint>();
  for (const row of endpoints.data?.results ?? []) if (!row.revoked_at && row.verification_state === "verified" && !live.has(row.channel)) live.set(row.channel, row);
  return <><ul className="grid min-w-0 gap-3" aria-label={t`Your connected channels`}>
    {channels.map(channel => {
      const endpoint = live.get(channel);
      const label = channelLabel(channel);
      return <li key={channel} className="grid min-w-0 gap-3 rounded-lg border border-line p-3">
        <div className="flex min-w-0 flex-wrap items-center gap-3">
          <span className="min-w-0 flex-1 font-semibold text-ink">{label}</span>
          <StatusPill label={endpoint?.effective_valid ? t`Connected` : endpoint ? t`Reconnect required` : t`Not connected`} tone={endpoint?.effective_valid ? "success" : "neutral"} />
          {endpoint ? <button type="button" className="desk-button" disabled={revoke.isPending}
            onClick={() => { revoke.reset(); setDisconnecting({ makerspaceId, endpoint }); }}>{t`Disconnect`}</button> : null}
          {!endpoint?.effective_valid && connecting !== channel ? <button type="button" className="desk-button" onClick={() => setConnecting(channel)}>{t`Connect`}</button> : null}
        </div>
        {endpoint?.verified_at ? <p className="text-xs text-muted">{t`Connected ${ph({ verifiedAt: new Date(endpoint.verified_at).toLocaleDateString(formatLocale()) })}.`}</p> : null}
        {connecting === channel && !endpoint?.effective_valid ? <ConnectChannel makerspaceId={makerspaceId} channel={channel} member={member}
          onDone={() => setConnecting(null)} /> : null}
      </li>;
    })}
  </ul>
    <ConfirmDialog open={selected !== null} title={t`Disconnect this channel?`}
      message={t`Personal notifications will stop on this channel. To use it again, reconnect and verify your account.`}
      tone="danger" confirmLabel={t`Disconnect`} pending={revoke.isPending} error={revoke.error}
      onCancel={() => setDisconnecting(null)} onConfirm={() => {
        if (selected && !revoke.isPending) revoke.mutate(selected.id, { onSuccess: () => setDisconnecting(null) });
      }} />
  </>;
}

export function connectedChannels(endpoints: readonly Endpoint[] | undefined): Set<ChannelKey> {
  return new Set((endpoints ?? []).filter(row => row.effective_valid).map(row => row.channel));
}
