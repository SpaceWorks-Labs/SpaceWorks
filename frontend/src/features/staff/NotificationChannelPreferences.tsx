import { ph, t } from "@lingui/core/macro";
import { SettingsQueryState } from "./SettingsQueryState";
import { DataTable } from "../../components/ui";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { staffRequest } from "../../lib/api";
import { DELIVERY_SETTINGS_KEY } from "./MakerspaceWebhookSettings";
import { useChannels } from "../notifications/channelsApi";
import { channelLabel } from "../notifications/channelCatalog";
import { MATRIX_TOGGLE_CELL, STICKY_FIRST_COLUMN } from "./matrixColumns";
import { NotificationDefaultEmails } from "./NotificationDefaultEmails";
import type {
  NotificationPreferenceCell,
  NotificationRulesResponse,
  PreferenceChange,
} from "./notificationRuleTypes";
import { LiveStatus } from "../../components/ui/LiveStatus";

type DeliverySettings = {
  slack_webhook_url_set: boolean;
  mattermost_webhook_url_set: boolean;
  discord_webhook_url_set: boolean;
  telegram_bot_token_set: boolean;
  telegram_group_chat_id: string;
};

type Props = {
  makerspaceId: number;
  rules: NotificationRulesResponse;
};

export function NotificationChannelPreferences({ makerspaceId, rules }: Props) {
  const queryClient = useQueryClient();
  const rulesPath = `/admin/makerspace/${makerspaceId}/notification-rules`;
  const queryKey = ["notification-rules", makerspaceId] as const;
  const settings = useQuery({
    queryKey: DELIVERY_SETTINGS_KEY(makerspaceId),
    queryFn: () =>
      staffRequest<DeliverySettings>(`/admin/makerspace/${makerspaceId}/api-settings`),
  });
  const hasMessaging = rules.channels.some(channel => channel.key === "sms" || channel.key === "whatsapp");
  const messaging = useChannels(makerspaceId, hasMessaging);

  const updatePreference = useMutation({
    mutationFn: (change: PreferenceChange) =>
      staffRequest<NotificationRulesResponse>(rulesPath, {
        method: "PATCH",
        body: JSON.stringify({ preferences: [change] }),
      }),
    onMutate: async (change) => {
      await queryClient.cancelQueries({ queryKey });
      const previous = queryClient.getQueryData<NotificationRulesResponse>(queryKey);
      queryClient.setQueryData<NotificationRulesResponse>(queryKey, (current) =>
        current
          ? {
              ...current,
              preferences: applyPreferenceChange(current.preferences, change),
            }
          : current,
      );
      return { previous };
    },
    onError: (_error, _change, context) => {
      if (context?.previous !== undefined) {
        queryClient.setQueryData(queryKey, context.previous);
      }
    },
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey });
      // Decision 2448: the console list says where member e-mail is still off.
      queryClient.invalidateQueries({ queryKey: ["staff", "makerspaces"] });
    },
  });

  const warnings = deliveryWarnings(rules.preferences, settings.data);
  for (const channel of ["sms", "whatsapp"] as const) {
    const config = messaging.data?.results.find(row => row.channel === channel);
    if (messaging.isSuccess && (!config?.enabled || !config.personal_enabled || config.activation_hold || !config.sender_key)
      && rules.preferences.some(cell => cell.channel === channel && cell.enabled)) {
      const name = channelLabel(channel);
      warnings.push(t`${name} needs sender setup or review under Chat alerts.`);
    }
  }

  return (
    <section aria-labelledby="notification-channel-heading" className="min-w-0">
      <h4 id="notification-channel-heading" className="text-sm font-semibold text-ink">
        {t`Notification channels per feature`}</h4>
      <p className="mt-2 text-sm text-muted">
        {t`Checked = enabled for that feature and channel. The Staff email notifications switch and per-member recipient toggles affect staff email only, not Telegram, Slack, or Mattermost.`}</p>
      {rules.channels.some(channel => channel.key === "whatsapp") ? <p className="mt-2 text-sm text-muted">{t`WhatsApp also requires an approved template binding for each event and audience. Configure bindings under Chat alerts.`}</p> : null}
      <SettingsQueryState query={settings} resource={t`channel setup`} />
      {hasMessaging ? <SettingsQueryState query={messaging} resource={t`messaging channel setup`} /> : null}
      <DataTable data={rules.features} getRowId={feature => feature.key} columns={[
        { key: "feature", header: t`Feature`, className: `font-semibold ${STICKY_FIRST_COLUMN}`, render: feature => feature.label },
        ...rules.channels.map(channel => ({ key: channel.key, header: channel.label, className: MATRIX_TOGGLE_CELL,
          render: (feature: NotificationRulesResponse["features"][number]) => {
            const checked = preferenceCell(rules.preferences, feature.key, channel.key)?.enabled ?? false;
            // F26: the name never changes with the state, and a save in flight does not disable the box under the focus.
            return <label className="inline-flex min-h-11 min-w-11 items-center justify-center">
              <input className="h-4 w-4 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus" aria-label={t`${ph({ channelLabel: channel.label })} for ${ph({ featureLabel: feature.label })}`}
                type="checkbox" checked={checked} aria-disabled={updatePreference.isPending || undefined}
                onChange={event => { if (!updatePreference.isPending) updatePreference.mutate({ feature: feature.key, channel: channel.key, enabled: event.target.checked }); }} />
            </label>;
          } })),
      ]} caption={t`Notification channels enabled per feature. Checked means enabled.`} emptyTitle={t`No notification channels yet.`} />
      <NotificationDefaultEmails features={rules.features} unchosen={rules.sent_by_default ?? []}
        busy={updatePreference.isPending}
        onStop={feature => updatePreference.mutate({ feature, channel: "email", enabled: false })} />
      {warnings.length ? (
        <LiveStatus as="div"
          className="mt-3 rounded-md border border-warn bg-warn-soft p-3 text-sm text-warn-ink"
          aria-live="polite"
        >
          <p className="font-semibold">{t`Delivery setup needed`}</p>
          <ul className="mt-1 list-disc pl-5">
            {warnings.map((warning) => (
              <li key={warning}>{warning}</li>
            ))}
          </ul>
        </LiveStatus>
      ) : null}

      {updatePreference.error ? (
        <p className="mt-3 text-sm text-danger" role="alert" aria-live="assertive">
          {updatePreference.error.message}
        </p>
      ) : null}
    </section>
  );
}

function preferenceCell(
  preferences: NotificationPreferenceCell[],
  feature: string,
  channel: string,
) {
  return preferences.find((cell) => cell.feature === feature && cell.channel === channel);
}

function applyPreferenceChange(
  preferences: NotificationPreferenceCell[],
  change: PreferenceChange,
) {
  const changed = preferences.some(
    (cell) => cell.feature === change.feature && cell.channel === change.channel,
  );
  if (!changed) return [...preferences, { ...change, source: "override" as const }];
  return preferences.map((cell) =>
    cell.feature === change.feature && cell.channel === change.channel
      ? { ...cell, enabled: change.enabled, source: "override" as const }
      : cell,
  );
}

function deliveryWarnings(
  preferences: NotificationPreferenceCell[],
  settings: DeliverySettings | undefined,
) {
  if (!settings) return [];
  const enabled = (channel: string) =>
    preferences.some((cell) => cell.channel === channel && cell.enabled);
  const warnings: string[] = [];
  if (enabled("slack") && !settings.slack_webhook_url_set) {
    warnings.push(t`Slack is enabled but its incoming webhook is not configured.`);
  }
  if (enabled("mattermost") && !settings.mattermost_webhook_url_set) {
    warnings.push(t`Mattermost is enabled but its incoming webhook is not configured.`);
  }
  if (enabled("discord") && !settings.discord_webhook_url_set) {
    warnings.push(t`Discord is enabled but its incoming webhook is not configured.`);
  }
  if (
    enabled("telegram") &&
    (!settings.telegram_bot_token_set || !settings.telegram_group_chat_id?.trim())
  ) {
    warnings.push(t`Telegram is enabled but its bot token or group chat ID is not configured.`);
  }
  return warnings;
}
