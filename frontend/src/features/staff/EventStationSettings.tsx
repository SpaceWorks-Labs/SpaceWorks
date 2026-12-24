import { t } from "@lingui/core/macro";
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { staffRequest } from "../../lib/api";
import { ConfirmDialog, ErrorBlock } from "../../components/ui";
import { LogoLoader } from "../../components/LogoLoader";
import { eventKeys } from "./eventsApi";
import { eventErrorText } from "./eventUi";
import { useCopyText } from "../../lib/useCopyText";
import { LiveStatus } from "../../components/ui/LiveStatus";

type StationStatus = {
  configured: boolean; enabled?: boolean; public_token?: string; version?: number;
  station_url?: string; rotated_at?: string;
};
type Rotation = { pin: string; public_token: string; version: number; station_url: string };

export function EventStationSettings({ eventId }: { eventId: number }) {
  const queryClient = useQueryClient();
  const [pin, setPin] = useState<string | null>(null);
  // P6-F14: a refused clipboard says so and shows the address to copy by hand.
  const clip = useCopyText(t`Couldn't copy. Select the station address below and copy it yourself.`);
  const [password, setPassword] = useState("");
  const [confirmRotate, setConfirmRotate] = useState(false);
  const [confirmDisable, setConfirmDisable] = useState(false);
  useEffect(() => {
    if (!pin) return undefined;
    const timeout = window.setTimeout(() => setPin(null), 60_000);
    return () => window.clearTimeout(timeout);
  }, [pin]);
  const query = useQuery({
    queryKey: eventKeys.checkinStation(eventId),
    queryFn: () => staffRequest<StationStatus>(`/admin/events/${eventId}/check-in/station/`),
  });
  const invalidate = () => queryClient.invalidateQueries({ queryKey: eventKeys.checkinStation(eventId) });
  const rotate = useMutation({
    // screens-01a F2: "Create" may only make the first PIN; the server refuses (409) when a live one exists.
    mutationFn: (createOnly: boolean) => staffRequest<Rotation>(`/admin/events/${eventId}/check-in/station/rotate/`, { method: "POST", body: JSON.stringify(createOnly ? { create_only: true } : {}) }),
    onSuccess: async (data) => { setPin(data.pin); await invalidate(); },
    onError: (error) => { if ((error as { status?: number }).status === 409) void invalidate(); },
  });
  const reveal = useMutation({
    mutationFn: () => staffRequest<{ pin: string; version: number }>(`/admin/events/${eventId}/check-in/station/reveal/`, { method: "POST", body: JSON.stringify({ current_password: password }) }),
    onSuccess: (data) => { setPin(data.pin); setPassword(""); },
  });
  const disable = useMutation({
    mutationFn: () => staffRequest<StationStatus>(`/admin/events/${eventId}/check-in/station/`, { method: "DELETE" }),
    onSuccess: async () => { setPin(null); await invalidate(); },
  });
  const status = query.isSuccess ? query.data : undefined;
  const error = rotate.error || reveal.error || disable.error;
  return <section className="mt-3 rounded-lg border border-line bg-panel p-3" aria-labelledby="station-settings-title">
    <h4 id="station-settings-title" className="font-semibold text-ink">{t`PIN check-in station`}</h4>
    <p className="mt-1 text-sm text-muted">{t`The PIN is scoped to this event and check-in window. Rotation immediately invalidates old station sessions.`}</p>
    {query.data?.configured ? <div className="mt-3 grid gap-2 text-sm"><p>{t`Status: `}<strong>{query.data.enabled ? t`enabled` : t`disabled`}</strong> {t` · version `}{query.data.version}</p>{query.data.station_url ? <div className="flex flex-wrap gap-2"><a className="desk-button" href={query.data.station_url} target="_blank" rel="noreferrer">{t`Open station`}</a><button className="desk-button" type="button" onClick={() => void clip.copy(query.data?.station_url ?? "")}>{clip.status === "copied" ? t`Copied` : t`Copy URL`}</button>
      {clip.message ? <p className="basis-full text-sm" role={clip.role}>{clip.message}</p> : null}
      {clip.status === "failed" ? <code className="basis-full select-all break-all">{query.data.station_url}</code> : null}</div> : null}</div> : status ? <p className="mt-2 text-sm text-muted">{t`No station PIN has been created.`}</p> : null}
    {query.isPending ? <LogoLoader label={t`Checking the station…`} size={48} className="min-h-16 py-3" /> : null}
    <ErrorBlock className="mt-3" error={query.error} resource={t`the station status`} onRetry={() => { void query.refetch(); }} />
    {pin ? <LiveStatus className="mt-3 rounded-md border border-warn bg-warn-soft p-3 tabular-nums text-xl text-warn-ink">{t`PIN: ${pin}`}</LiveStatus> : null}
    <div className="mt-3 flex flex-wrap gap-2">{status ? <button className="desk-button-primary" type="button" disabled={rotate.isPending} onClick={() => (status.configured ? setConfirmRotate(true) : rotate.mutate(true))}>{status.configured ? t`Rotate PIN` : t`Create PIN`}</button> : null}{query.data?.enabled ? <button className="desk-button-danger" type="button" disabled={disable.isPending} onClick={() => setConfirmDisable(true)}>{t`Disable`}</button> : null}</div>
    {query.data?.enabled ? <form className="mt-3 flex flex-wrap gap-2" onSubmit={(event) => { event.preventDefault(); reveal.mutate(); }}><label className="sr-only" htmlFor="station-current-password">{t`Current password`}</label><input id="station-current-password" className="desk-input min-w-0 flex-1 basis-48" type="password" autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} placeholder={t`Current password`} /><button className="desk-button" type="submit" disabled={!password || reveal.isPending}>{t`Reveal PIN`}</button></form> : null}
    {error ? <p className="mt-2 text-sm text-danger" role="alert">{eventErrorText(error)}</p> : null}
    <ConfirmDialog open={confirmDisable} tone="danger" title={t`Disable the check-in station?`}
      message={t`The PIN stops working and every open check-in station signs out. You can create a new PIN later.`}
      confirmLabel={t`Disable`} pending={disable.isPending} onCancel={() => setConfirmDisable(false)}
      onConfirm={() => disable.mutate(undefined, { onSettled: () => setConfirmDisable(false) })} />
    <ConfirmDialog open={confirmRotate} tone="danger" title={t`Rotate the station PIN?`}
      message={t`The old PIN stops working at once and every open check-in station signs out. Share the new PIN with the door team.`}
      confirmLabel={t`Rotate PIN`} pending={rotate.isPending} onCancel={() => setConfirmRotate(false)}
      onConfirm={() => rotate.mutate(false, { onSettled: () => setConfirmRotate(false) })} />
  </section>;
}
