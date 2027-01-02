import { ph, t } from "@lingui/core/macro";
import { Trans } from "@lingui/react/macro";
import { SettingsQueryState } from "./SettingsQueryState";
import { SettingsRow } from "../../components/ui";
import { useEffect, useState, type FormEvent } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { StatusPill as Badge, ConfirmDialog, ListRow, OverflowMenu, EmptyState, ErrorBlock, ErrorText, Field } from "../../components/ui";
import { staffRequest } from "../../lib/api";
import { isRetryable, placeFieldErrors } from "../../lib/api/errors";
import { type Makerspace, useStaffGet } from "./StaffPanels";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { PagePager } from "../../components/ui/PagePager";
import { useStepBackPage } from "../../lib/useStepBackPage";

type KioskStation = {
  id: number;
  name: string;
  kind: "scanner" | "handover";
  enabled: boolean;
  public_token: string | null;
  version: number | null;
  station_url: string | null;
  pin?: string;
};

// A new or withdrawn PIN revokes the station credential, and the tablet then deletes its unsynced offline handovers
// at its next sync (the stolen-tablet case), so both confirmations say so (decision 2177, persona-fx-lending-r3 F6).
const offlineHandoversDeleted = () => t({ id: "kiosk_station.offline_handovers_deleted",
  message: "Handovers saved offline on this station that have not reached the server yet are deleted from it. Let it sync first unless the device is lost or stolen." });

// Phase 9b kiosk Station administration. A freshly created or rotated PIN is shown once
// from the mutation result and never cached; the list query never carries a PIN.
export function KioskStationSettings({ makerspace }: { makerspace: Makerspace }) {
  const queryClient = useQueryClient();
  const key = ["kiosk-stations", makerspace.id];
  const [page, setPage] = useState(1);
  const stations = useStaffGet<{ count: number; results: KioskStation[] }>(page === 1 ? key : [...key, page],
    `/admin/makerspace/${makerspace.id}/kiosk-stations/${page === 1 ? "" : `?page=${page}`}`);
  useStepBackPage(stations, page, setPage);
  const rows = stations.data?.results ?? [];
  const [name, setName] = useState("");
  const [kind, setKind] = useState<KioskStation["kind"]>("handover");
  const [secret, setSecret] = useState<KioskStation | null>(null);
  const [revealFor, setRevealFor] = useState<KioskStation | null>(null);
  const [rotateFor, setRotateFor] = useState<KioskStation | null>(null);
  const [password, setPassword] = useState("");
  // screens-01a F22: a shown PIN leaves the screen after a minute, as on the event station.
  useEffect(() => {
    if (!secret?.pin) return;
    const timer = window.setTimeout(() => setSecret(null), 60_000);
    return () => window.clearTimeout(timer);
  }, [secret]);
  const refresh = () => queryClient.invalidateQueries({ queryKey: key });

  const create = useMutation({
    mutationFn: () => staffRequest<KioskStation>(`/admin/makerspace/${makerspace.id}/kiosk-stations/`, {
      method: "POST", body: JSON.stringify({ name, kind }),
    }),
    onSuccess: (station) => { setSecret(station); setName(""); refresh(); },
  });
  const rotate = useMutation({
    mutationFn: (id: number) => staffRequest<KioskStation>(`/admin/kiosk-stations/${id}/rotate/`, { method: "POST" }),
    onSuccess: (station) => { setSecret(station); refresh(); },
  });
  const disable = useMutation({
    mutationFn: (id: number) => staffRequest<KioskStation>(`/admin/kiosk-stations/${id}/`, { method: "DELETE" }),
    onSuccess: () => { setSecret(null); refresh(); },
  });

  const reveal = useMutation({
    mutationFn: (station: KioskStation) => staffRequest<{ pin: string; version: number }>(`/admin/kiosk-stations/${station.id}/reveal/`, {
      method: "POST", body: JSON.stringify({ current_password: password }),
    }),
    onSuccess: (data, station) => { setSecret({ ...station, pin: data.pin }); setRevealFor(null); setPassword(""); },
  });

  const canCreate = !stations.error && !create.isPending && Boolean(name.trim());
  const createStation = () => { if (canCreate) create.mutate(); };
  const revealPin = () => { if (revealFor && password && !reveal.isPending) reveal.mutate(revealFor); };
  const createErrors = placeFieldErrors(create.error, ["name", "kind"]);
  const revealErrors = placeFieldErrors(reveal.error, ["current_password"]);

  function submit(event: FormEvent) {
    event.preventDefault();
    createStation();
  }

  return <SettingsRow label={t`Kiosk stations`} helper={t`A Station PIN only unlocks the kiosk. Every handover still needs a signed-in staff operator, and is recorded against that person.`}><div className="@container grid min-w-0 gap-4">
    <form className="mt-4 flex flex-wrap items-end gap-3" onSubmit={submit}>
      <Field label={t`Name`} error={createErrors.on("name")}><input id="kiosk-station-name" className="desk-input" required maxLength={160} value={name} onChange={(event) => setName(event.target.value)} /></Field>
      <Field label={t`Kind`} error={createErrors.on("kind")}><select className="desk-input max-w-full" value={kind} onChange={(event) => setKind(event.target.value === "scanner" ? "scanner" : "handover")}>
        <option value="handover">{t`Handover`}</option>
        <option value="scanner">{t`Scanner`}</option>
      </select></Field>
      <button className="desk-button-primary" type="submit" disabled={!canCreate}>{t`Create station`}</button>
    </form>
    {createErrors.general ? <ErrorText message={createErrors.general} onRetry={canCreate && isRetryable(create.error) ? createStation : undefined} /> : null}
    {secret?.pin ? <LiveStatus as="div" className="mt-4 rounded-md border border-line p-3">
      <p className="text-sm"><Trans>PIN for <strong>{ph({ stationName: secret.name })}</strong> (shown once): <span className="tabular-nums text-lg tracking-widest">{ph({ pin: secret.pin })}</span></Trans></p>
      {secret.station_url ? <p className="mt-1 break-all code-text text-xs text-muted">{secret.station_url}</p> : null}
    </LiveStatus> : null}

    {!stations.isLoading && !stations.error && !rows.length ? <EmptyState message={t`No stations yet. Create your first station.`} /> : null}
    <ErrorBlock error={rotateFor ? null : rotate.error} onRetry={() => { if (rotate.variables !== undefined) rotate.mutate(rotate.variables); }} />
    <ErrorBlock error={disable.error} onRetry={() => { if (disable.variables !== undefined) disable.mutate(disable.variables); }} />
    <SettingsQueryState query={stations} resource={t`kiosk stations`} />
    <ul className="mt-4 grid gap-2">
      {rows.map(station => <li key={station.id}>
        <ListRow title={station.name} meta={<span className="flex flex-wrap items-center gap-2">
          <Badge label={station.kind === "scanner" ? t`Scanner` : t`Handover`} /><Badge label={station.enabled ? t`Enabled` : t`Disabled`} tone={station.enabled ? "success" : "warn"} />
        </span>} right={<div className="flex flex-wrap items-center gap-2">
          <button className="desk-button" type="button" disabled={rotate.isPending} onClick={() => { rotate.reset(); if (station.enabled) setRotateFor(station); else rotate.mutate(station.id); }}>{station.enabled ? t`Rotate PIN` : t`Re-enable with new PIN`}</button>
          {station.enabled ? <OverflowMenu label={t`Actions for ${ph({ stationName: station.name })}`} actions={[
            { label: t`Reveal PIN`, onClick: () => { reveal.reset(); setRevealFor(station); setPassword(""); } },
            { label: t`Disable`, tone: "danger", onClick: () => disable.mutate(station.id), pending: disable.isPending,
              confirm: { title: t`Disable station?`, message: `${t`${ph({ stationName: station.name })} is locked out until it is re-enabled with a new PIN.`} ${offlineHandoversDeleted()}`, confirmLabel: t`Disable station` } },
          ]} /> : null}
        </div>} />
      </li>)}
    </ul>
    <PagePager page={page} setPage={setPage} count={stations.data?.count} disabled={stations.isFetching} />
    {revealFor ? <form className="mt-4 flex flex-wrap items-end gap-3" onSubmit={(event) => { event.preventDefault(); revealPin(); }}>
      <Field label={t`Your current password to reveal ${ph({ revealForName: revealFor.name })}`} error={revealErrors.on("current_password")}><input className="desk-input" type="password" autoComplete="current-password" required value={password} onChange={(event) => setPassword(event.target.value)} /></Field>
      <button className="desk-button-primary" type="submit" disabled={reveal.isPending || !password}>{t`Reveal`}</button>
      <button className="desk-button" type="button" onClick={() => setRevealFor(null)}>{t`Cancel`}</button>
      {revealErrors.general ? <ErrorText message={revealErrors.general} onRetry={password && isRetryable(reveal.error) ? revealPin : undefined} /> : null}
    </form> : null}
    <ConfirmDialog open={rotateFor !== null} tone="danger" pending={rotate.isPending} error={rotate.error}
      confirmLabel={rotate.error && isRetryable(rotate.error) ? t`Retry` : t`Rotate PIN`}
      title={t`Rotate the PIN for ${ph({ rotateForName: rotateFor?.name ?? "" })}?`}
      message={`${t`The current PIN stops working at once. Anyone using this station must enter the new PIN, which is shown once.`} ${offlineHandoversDeleted()}`}
      onCancel={() => { setRotateFor(null); rotate.reset(); }}
      onConfirm={() => { if (rotateFor && !rotate.isPending) rotate.mutate(rotateFor.id, { onSuccess: () => setRotateFor(null) }); }} />
  </div></SettingsRow>;
}
