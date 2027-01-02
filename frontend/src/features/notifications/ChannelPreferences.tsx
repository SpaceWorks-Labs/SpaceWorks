import { t } from "@lingui/core/macro";
import { useId, useState } from "react";

import { categoryLabel, channelLabel, CONNECTABLE } from "./channelCatalog";
import { useSavePreferences, type ChannelKey, type Selection } from "./channelsApi";
import { BoxArt } from "../../components/BoxSpinner";
import { notificationEventLabel } from "./notificationEventLabels";
import { PersonalQuietHours } from "./PersonalQuietHours";
import { EventSupport } from "./EventSupport";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { useUnsavedWork } from "../../lib/unsavedWork";

/**
 * Per category, which channels this person receives on (several may be chosen) and whether
 * email may stand in when none of them could deliver. Only channels the space enabled are
 * listed; chat channels can be chosen once connected. Required security notices use verified media independently of these choices.
 */
export function ChannelPreferences({ makerspaceId, preferences, connected, member = false }: {
  makerspaceId: number; preferences: Selection[]; connected: ReadonlySet<ChannelKey>; member?: boolean;
}) {
  const [draft, setDraft] = useState(preferences);
  const reasonId = useId();
  const save = useSavePreferences(makerspaceId, member);
  const shown = draft.filter(row => row.available_channels?.length);
  const edited = shown.filter(row => {
    const original = preferences.find(item => item.category === row.category);
    return row.channels.length !== original?.channels.length || row.channels.some(channel => !original.channels.includes(channel))
      || row.email_fallback !== original?.email_fallback
      || JSON.stringify(row.event_overrides ?? {}) !== JSON.stringify(original?.event_overrides ?? {})
      || JSON.stringify(row.quiet_hours ?? {}) !== JSON.stringify(original?.quiet_hours ?? {});
  });
  const dirty = edited.length > 0;
  useUnsavedWork(dirty);
  const update = (category: string, patch: Partial<Selection>) =>
    setDraft(current => current.map(row => row.category === category ? { ...row, ...patch } : row));
  if (!shown.length) return <p className="text-sm text-muted">{t`There are no notifications to choose channels for in this space yet.`}</p>;
  return <form className="grid min-w-0 gap-3" aria-label={t`Where your notifications go`} onSubmit={event => {
    event.preventDefault();
    // Defaults may contain channels disabled by the tenant or source module.
    save.mutate(edited.map(row => ({ ...row,
      channels: row.channels.filter(channel => row.available_channels?.includes(channel)),
    })), { onSuccess: data => setDraft(data.preferences) });
  }}>
    {shown.map(row => {
      const name = categoryLabel(row.category);
      return <fieldset key={row.category} className="grid min-w-0 gap-1 rounded-lg border border-line p-3">
        <legend className="px-1 text-sm font-semibold text-ink">{name}</legend>
        <div className="flex min-w-0 flex-wrap gap-x-4">
          {(row.available_channels ?? []).map(channel => {
            const needsConnection = (CONNECTABLE.includes(channel) || channel === "sms") && !connected.has(channel);
            const checked = row.channels.includes(channel);
            return <label key={channel} className="flex min-h-11 items-center gap-2 text-sm">
              <input className="h-4 w-4" type="checkbox" checked={checked} disabled={save.isPending || (needsConnection && !checked)}
                aria-label={`${name}: ${channelLabel(channel)}`}
                aria-describedby={needsConnection ? `${reasonId}-${row.category}-${channel}` : undefined}
                onChange={event => update(row.category, { channels: event.target.checked
                  ? [...row.channels, channel] : row.channels.filter(item => item !== channel) })} />
              <span>{channelLabel(channel)}{needsConnection ? <span className="text-muted" id={`${reasonId}-${row.category}-${channel}`}> ({channel === "sms" ? t`allow SMS first` : t`connect first`})</span> : null}</span>
            </label>;
          })}
        </div>
        <label className="flex min-h-11 items-center gap-2 text-sm text-muted">
          <input className="h-4 w-4" type="checkbox" checked={row.email_fallback} disabled={save.isPending}
            onChange={event => update(row.category, { email_fallback: event.target.checked })} />
          {t`Email me if none of these could deliver`}</label>
        <PersonalQuietHours value={row.quiet_hours} disabled={save.isPending}
          onChange={quiet_hours => update(row.category, { quiet_hours })} />
        {row.events?.length ? <details>
          <summary className="min-h-11 cursor-pointer py-2 text-sm">{t`Choose events in this category`}</summary>
          <div className="grid gap-1">{row.events.map(event => <label key={event.key} className="flex min-h-11 items-center gap-2 text-sm">
            <input type="checkbox" className="h-4 w-4" disabled={save.isPending || event.mandatory}
              checked={event.mandatory || (row.event_overrides?.[event.key] ?? event.enabled)}
              aria-label={`${name}: ${notificationEventLabel(event.key)}`}
              aria-describedby={event.reason ? `${reasonId}-${event.key}` : undefined} onChange={change => update(row.category,
                { event_overrides: { ...row.event_overrides, [event.key]: change.target.checked } })} />
            <span>{notificationEventLabel(event.key)}{event.reason ? <span className="block text-muted" id={`${reasonId}-${event.key}`}>{event.reason}</span> : null}
              <EventSupport event={event} /></span>
          </label>)}</div>
        </details> : null}
      </fieldset>;
    })}
    {save.error ? <p role="alert" className="text-sm text-danger">{save.error.message}</p> : null}
    {save.isSuccess && !dirty ? <LiveStatus className="text-sm text-muted">{t`Saved.`}</LiveStatus> : null}
    <div className="flex flex-wrap gap-2">
      <button className="desk-button" type="submit" disabled={!dirty || save.isPending}>{save.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Save choices`}</button>
      {dirty ? <button className="desk-button" type="button" onClick={() => setDraft(preferences)}>{t`Discard`}</button> : null}
    </div>
  </form>;
}
