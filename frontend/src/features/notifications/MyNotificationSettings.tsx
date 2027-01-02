import { ph, t } from "@lingui/core/macro";
import { useEffect, useRef } from "react";
import { useSearchParams } from "react-router-dom";

import { readSession } from "../../lib/safeStorage";
import { ErrorBlock } from "../../components/ui";
import { CONNECTABLE } from "./channelCatalog";
import { useEndpoints, useOAuthReturn, usePreferences, useVerifyChallenge } from "./channelsApi";
import { ChannelDeliveryLog } from "./ChannelDeliveryLog";
import { ChannelPreferences } from "./ChannelPreferences";
import { PlatformNoticeChoices } from "./PlatformNoticeChoices";
import { connectedChannels, PersonalChannels } from "./PersonalChannels";
import { slackInstallKey, useCompleteSlackInstall } from "./SlackInstallation";
import { slackPkceHint } from "./slackPkceHint";
import { SmsConsent } from "./SmsConsent";
import { useSmsConsent } from "./smsConsentApi";
import { LogoLoader } from "../../components/LogoLoader";
import { isRetryable } from "../../lib/api/errors";
import { LiveStatus } from "../../components/ui/LiveStatus";

/** Return parameters an OAuth provider sign-in (Slack, Discord, Mattermost) lands back with. */
const RETURN_KEYS = ["notify_challenge", "code", "state", "error", "error_description"] as const;

/**
 * A person's own notification setup in one makerspace, shared by the staff console and the
 * member portal: connect chat accounts, choose channels per category, see recent deliveries.
 * Offered channels come from the server's `available_channels`, which already applies the
 * space's channel switches, modules and features.
 */
export function MyNotificationSettings({ makerspaceId, member = false }: { makerspaceId: number; member?: boolean }) {
  const preferences = usePreferences(makerspaceId, member);
  const endpoints = useEndpoints(makerspaceId, member);
  const smsConsent = useSmsConsent(makerspaceId, true, member);
  const verify = useVerifyChallenge(makerspaceId, member);
  const install = useCompleteSlackInstall(makerspaceId);
  const [search, setSearch] = useSearchParams();
  const handled = useRef(false);
  const state = search.get("state");
  const isInstall = !member && !!state && readSession(slackInstallKey(makerspaceId)) === state;
  const returned = useOAuthReturn(makerspaceId, isInstall ? null : state, member);
  const challengeId = returned.data?.oauth_return.challenge_id;
  useEffect(() => {
    if (handled.current || (!challengeId && !isInstall)) return;
    handled.current = true;
    const proof = { code: search.get("code") ?? undefined, state: search.get("state") ?? undefined };
    if (isInstall) install.mutate(proof);
    else if (challengeId) verify.mutate({ challengeId, ...proof });
    const next = new URLSearchParams(search);
    RETURN_KEYS.forEach(key => next.delete(key));
    if (member) next.set("section", "channels");
    setSearch(next, { replace: true });
  }, [challengeId, isInstall, state, search, setSearch, verify, install, makerspaceId, member]);
  if (preferences.isLoading) return <LogoLoader label={t`Loading your notification settings…`} size={48} className="min-h-16 py-3" />;
  if (preferences.error || !preferences.data) return <ErrorBlock error={preferences.error ?? new Error(t`Couldn't load your notification settings.`)}
    onRetry={isRetryable(preferences.error) ? () => { for (const query of [preferences, endpoints, smsConsent]) if (query.error && isRetryable(query.error)) void query.refetch(); } : undefined} />;
  const rows = preferences.data.preferences;
  const offered = new Set(rows.flatMap(row => row.available_channels ?? []));
  const chat = CONNECTABLE.filter(channel => offered.has(channel)
    || endpoints.data?.results.some(endpoint => endpoint.channel === channel && !endpoint.revoked_at));
  const connected = connectedChannels(endpoints.error ? [] : endpoints.data?.results);
  const sms = !smsConsent.error ? smsConsent.data?.sms : undefined;
  if (sms?.available && sms.consented && sms.phone_verified && !sms.suppressed) connected.add("sms");
  return <div className="grid min-w-0 gap-6">
    {returned.error ? <p role="alert">{t`Couldn't validate the connection return: ${ph({ errorMessage: returned.error.message })}`}</p> : null}
    {verify.isError ? <p role="alert" className="text-sm text-danger">{t`Couldn't finish connecting: ${ph({ errorMessage: verify.error.message })}`}</p> : null}
    {verify.isSuccess ? <LiveStatus className="text-sm text-muted">{t`Connected.`}</LiveStatus> : null}
    {install.isError ? <><p role="alert">{t`Couldn't install Slack: ${ph({ errorMessage: install.error.message })}`}</p><p className="text-sm text-muted">{slackPkceHint()}</p></> : null}
    {install.isSuccess ? <LiveStatus>{t`Slack app installed. You can now enable personal messages in channel settings.`}</LiveStatus> : null}
    {preferences.data.platform_events?.length ? <PlatformNoticeChoices makerspaceId={makerspaceId} member={member}
      events={preferences.data.platform_events} /> : null}
    <SmsConsent makerspaceId={makerspaceId} member={member} />
    <section aria-label={t`Connected channels`} className="grid min-w-0 gap-3">
      <h3 className="title-section">{t`Your channels`}</h3>
      <PersonalChannels makerspaceId={makerspaceId} channels={chat} member={member} />
    </section>
    <section aria-label={t`Notification choices`} className="grid min-w-0 gap-3">
      <h3 className="title-section">{t`What goes where`}</h3>
      <ChannelPreferences key={JSON.stringify(rows)} makerspaceId={makerspaceId} preferences={rows} member={member}
        connected={connected} />
    </section>
    <ChannelDeliveryLog makerspaceId={makerspaceId} member={member} title={t`Recent deliveries`} />
  </div>;
}
