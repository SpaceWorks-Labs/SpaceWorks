import { useState } from "react";
import { removeSession, writeSession } from "../../lib/safeStorage";
import { safeExternalUrl } from "../../lib/urlSafety";
import { t } from "@lingui/core/macro";
import { currentSessionContext } from "../../lib/api/sessionContext";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { staffRequest } from "../../lib/api";
import { ErrorBlock } from "../../components/ui";
import { slackPkceHint } from "./slackPkceHint";

export const slackInstallKey = (id: number) => `notification-slack-install:${currentSessionContext()}:${id}`;

export function useCompleteSlackInstall(makerspaceId: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (proof: { code?: string; state?: string }) => staffRequest(
      `/integrations/makerspace/${makerspaceId}/slack/oauth/callback`, { method: "POST", body: JSON.stringify(proof) }),
    onSuccess: () => {
      removeSession(slackInstallKey(makerspaceId));
      return client.invalidateQueries({ queryKey: ["notify-contract", makerspaceId] });
    },
  });
}

export function SlackInstallation({ makerspaceId, configured }: { makerspaceId: number; configured: boolean }) {
  const [connectUrl, setConnectUrl] = useState<string | null>(null);
  const start = useMutation({
    mutationFn: () => staffRequest<{ connect_url: string }>(
      `/integrations/makerspace/${makerspaceId}/slack/install/start`, { method: "POST" }),
    onSuccess: data => {
      const url = safeExternalUrl(data.connect_url);
      const state = url ? new URL(url).searchParams.get("state") : null;
      setConnectUrl(state && writeSession(slackInstallKey(makerspaceId), state) ? url : null);
    },
  });
  return <div className="grid gap-2">
    <p className="text-sm text-muted">{t`Save the app credentials, then install it in Slack to verify its workspace and receive its bot token.`}</p>
    <p className="text-sm text-muted">{slackPkceHint()}</p>
    <button className="desk-button" type="button" disabled={!configured || start.isPending} onClick={() => { setConnectUrl(null); start.mutate(); }}>{t`Install Slack app`}</button>
    {connectUrl ? <a className="desk-button" href={connectUrl}>{t`Continue to Slack`}</a> : start.isSuccess
      ? <p role="alert" className="text-sm text-danger">{t`Could not prepare the Slack sign-in in this browser.`}</p> : null}
    {start.error ? <ErrorBlock error={start.error} onRetry={configured ? () => start.mutate() : undefined} /> : null}
  </div>;
}
