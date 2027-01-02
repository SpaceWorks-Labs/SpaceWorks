import { t } from "@lingui/core/macro";
import { SettingsQueryState } from "./SettingsQueryState";
import { SettingsEditorActions } from "./SettingsEditorActions";
import { SettingsRow } from "../../components/ui";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { staffRequest } from "../../lib/api";
import { channelLabel, channelSpecs } from "../notifications/channelCatalog";
import { LogoLoader } from "../../components/LogoLoader";
import { MoneyNoticeTiming, type MoneyNoticeOptions } from "./MoneyNoticeTiming";
import { LiveStatus } from "../../components/ui/LiveStatus";

type Policy = { available_event_options?: string[]; event_options?: MoneyNoticeOptions; quiet_start: string; quiet_end: string; digest_at: string; channels: string[]; bounce_configured: boolean; daily_digest_default: boolean };
const channels = ["email", "telegram", "slack", "mattermost", "discord", "native_push", "webhook", "sms", "whatsapp"];

/** Channels this space can use, plus any already saved, so a switched-off channel can still be unticked (F35). */
function offeredChannels(selected: string[], modules?: readonly string[]) {
  const needed = new Map<string, string | null>(channelSpecs().map(spec => [spec.key, spec.module]));
  return channels.filter(channel => {
    const module = needed.get(channel);
    return !modules || !module || modules.includes(module) || selected.includes(channel);
  });
}

export function NotificationTimingSettings({ makerspaceId, timezone, modules }: { makerspaceId: number; timezone?: string; modules?: readonly string[] }) {
  const client = useQueryClient();
  const key = ["notification-timing", makerspaceId];
  const path = `/integrations/makerspace/${makerspaceId}/timing-policy`;
  const policy = useQuery({ queryKey: key, queryFn: () => staffRequest<Policy>(path) });
  const [draft, setDraft] = useState<Policy | null>(null);
  const [secret, setSecret] = useState("");
  const values = draft ?? policy.data;
  const save = useMutation({ mutationFn: () => staffRequest<Policy>(path, { method: "PATCH", body: JSON.stringify({
    quiet_start: values?.quiet_start, quiet_end: values?.quiet_end, digest_at: values?.digest_at, channels: values?.channels, daily_digest_default: values?.daily_digest_default,
    ...(values?.event_options ? { event_options: values.event_options } : {}),
    ...(secret ? { bounce_secret: secret } : {}),
  }) }), onSuccess: (data) => { client.setQueryData(key, data); setDraft(null); setSecret(""); } });
  return <SettingsQueryState query={policy} resource={t`timing`}><SettingsRow label={t`Notification delivery times`} helper={t`Quiet hours and the time of the daily digest.`}><form className="@container grid gap-3 rounded-lg border border-line p-4" onSubmit={(event) => { event.preventDefault(); save.mutate(); }} aria-label={t`Notification delivery times`}>

    <p className="text-sm text-muted">{timezone ? t`Times use ${timezone}. Enable quiet hours and digests in Features. Safety alerts remain immediate; members can override the daily digest default in their preferences.` : t`Times use the makerspace timezone. Enable quiet hours and digests in Features. Safety alerts remain immediate; members can override the daily digest default in their preferences.`}</p>
    {values ? <fieldset className="grid gap-3 @lg:grid-cols-3" disabled={save.isPending}>
      {(["quiet_start", "quiet_end", "digest_at"] as const).map((name) => <label key={name} className="grid gap-1 text-sm">{name === "quiet_start" ? t`Quiet from` : name === "quiet_end" ? t`Quiet until` : t`Daily digest at`}<input className="desk-input" type="time" required value={values[name].slice(0, 5)} onChange={(event) => setDraft({ ...values, [name]: event.target.value })} /></label>)}
      <label className="min-h-11 flex gap-2 text-sm @lg:col-span-3"><input type="checkbox" checked={values.daily_digest_default} onChange={(event) => setDraft({ ...values, daily_digest_default: event.target.checked })} />{t`Daily digests on by default`}</label>
      <div className="flex flex-wrap gap-3 @lg:col-span-3">{offeredChannels(policy.data?.channels ?? [], modules).map((channel) => <label key={channel} className="min-h-11 flex gap-2 text-sm"><input type="checkbox" checked={values.channels.includes(channel)} onChange={(event) => setDraft({ ...values, channels: event.target.checked ? [...values.channels, channel] : values.channels.filter((item) => item !== channel) })} />{channelLabel(channel)}</label>)}</div>
      <label className="grid gap-1 text-sm @lg:col-span-3">{t`Inbound bounce signing secret`}<input type="password" className="desk-input" autoComplete="new-password" minLength={32} maxLength={200} value={secret} onChange={(event) => setSecret(event.target.value)} /><span className="text-xs text-muted">{values.bounce_configured ? t`Configured. Leave blank to keep it; enter a new secret to rotate.` : t`Use at least 32 characters. Configure the same secret in your provider adapter.`}</span></label>
      <MoneyNoticeTiming allowed={values.available_event_options} value={values.event_options ?? {}} onChange={event_options => setDraft({ ...values, event_options })} />
    </fieldset> : <LogoLoader label={t`Loading delivery times…`} size={48} className="min-h-16 py-3" />}
    {policy.error || save.error ? <p role="alert" className="text-danger">{(save.error ?? policy.error)?.message}</p> : null}
    <SettingsEditorActions dirty={Boolean(draft || secret)} onDiscard={() => { setDraft(null); setSecret(""); }} pending={save.isPending} disabled={!values || save.isPending} />
    {save.isSuccess && !draft && !secret ? <LiveStatus>{t`Delivery policy saved.`}</LiveStatus> : null}
  </form></SettingsRow></SettingsQueryState>;
}
