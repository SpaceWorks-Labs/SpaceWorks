import { t } from "@lingui/core/macro";
import { useId, useState } from "react";
import { type EventChoice, useSavePlatformPreferences } from "./channelsApi";
import { notificationEventLabel } from "./notificationEventLabels";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { useUnsavedWork } from "../../lib/unsavedWork";

export function PlatformNoticeChoices({ makerspaceId, events, member }: {
  makerspaceId: number; events: EventChoice[]; member: boolean;
}) {
  const [draft, setDraft] = useState<Record<string, boolean>>({});
  const reasonId = useId();
  const save = useSavePlatformPreferences(makerspaceId, member);
  const dirty = Object.keys(draft).length > 0;
  useUnsavedWork(dirty);
  return <form aria-label={t`Account and hosting notices`} className="grid gap-3" onSubmit={event => {
    event.preventDefault();
    save.mutate(draft, { onSuccess: () => setDraft({}) });
  }}>
    <h3 className="title-section">{t`Account and hosting notices`}</h3>
    <p className="text-sm text-muted">{t`Security notices use your verified media even during quiet hours. Legal suppression and withdrawn consent still apply.`}</p>
    {events.map(event => <label key={event.key} className="flex min-h-11 items-start gap-3 text-sm">
      <input type="checkbox" className="mt-1 h-4 w-4" checked={draft[event.key] ?? event.enabled}
        disabled={event.mandatory || save.isPending} aria-label={notificationEventLabel(event.key)}
        aria-describedby={[event.mandatory && `${reasonId}-${event.key}-required`, event.reason && `${reasonId}-${event.key}`].filter(Boolean).join(" ") || undefined}
        onChange={change => setDraft(current => ({ ...current, [event.key]: change.target.checked }))} />
      <span>{notificationEventLabel(event.key)}{event.mandatory ? <strong className="ml-2" id={`${reasonId}-${event.key}-required`}>{t`Required`}</strong> : null}
        {event.reason ? <span className="block text-muted" id={`${reasonId}-${event.key}`}>{event.reason}</span> : null}</span>
    </label>)}
    {save.error ? <p role="alert">{save.error.message}</p> : null}
    {save.isSuccess && !dirty ? <LiveStatus>{t`Saved.`}</LiveStatus> : null}
    <button type="submit" className="desk-button w-fit" disabled={!dirty || save.isPending}>{t`Save account notice choices`}</button>
  </form>;
}
