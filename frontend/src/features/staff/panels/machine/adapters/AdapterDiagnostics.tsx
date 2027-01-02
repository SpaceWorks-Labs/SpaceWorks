import { Trans } from "@lingui/react/macro";
import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { Callout, ConfirmDialog, Field, RelativeTime, StatusPill } from "../../../../../components/ui";
import { ArtifactGallery } from "./ArtifactGallery";
import { LoadedForm } from "../../../LoadedForm";
import { adapterError, adapterErrorMessage } from "./adapterCopy";
import type { AdapterSummary, Binding } from "./adaptersApi";
import { mediaApi, mediaKeys, type ConfigVersion } from "./adaptersMediaApi";
import { useTargetLabel } from "./bindingTargets";
import { BoxArt } from "../../../../../components/BoxSpinner";
import { LiveStatus } from "../../../../../components/ui/LiveStatus";
import { useUnsavedWork } from "../../../../../lib/unsavedWork";
import { UnitLimitNote } from "../../../units/unitLimit";

const healthTone = (health: string | undefined) => health === "ok" ? "success" as const : health === "degraded" ? "warn" as const : health === "failing" ? "danger" as const : "neutral" as const;
export const healthLabel = (health: string | undefined) => health === "ok" ? t`Healthy` : health === "degraded" ? t`Degraded` : health === "failing" ? t`Failing` : t`Not reported`;

/** Adapter health, firmware and a log bundle on request (decision 321e). The bundle is private, seven days, and opening it is audited. */
export function AdapterDiagnostics({ makerspaceId, adapter, bundles }: { makerspaceId: number; adapter: AdapterSummary; bundles: boolean }) {
  const client = useQueryClient();
  const rows = adapter.bindings.filter(row => row.capabilities.includes("diagnostics"));
  const label = useTargetLabel(makerspaceId, rows);
  const [picked, setPicked] = useState("");
  const binding: Binding | undefined = rows.find(row => row.id === picked) ?? rows[0];
  const ask = useMutation({ mutationFn: () => mediaApi.requestLogBundle(binding!.id), onSuccess: () => { void client.invalidateQueries({ queryKey: ["device-adapters", "artifacts"] }); } });
  const list = useQuery({ queryKey: mediaKeys.artifacts(binding?.id ?? "", "log_bundle"), queryFn: () => mediaApi.artifacts(binding!.id, "log_bundle"), enabled: Boolean(binding) && bundles, refetchInterval: ask.isSuccess ? 10_000 : false });
  const dropped = adapter.telemetry_dropped_7d ?? 0;
  return <div className="grid gap-4">
    {dropped > 0 ? <Callout size="inline" tone="warn" lead={t`${ph({ dropped: dropped.toLocaleString() })} telemetry samples dropped: limit reached`}
      body={t`In the last 7 days. This space reached its telemetry limit, so new readings were not stored. Ask the platform operator to raise it.`} /> : null}
    <dl className="grid gap-2 rounded-2xl border border-line bg-panel p-4 text-sm sm:grid-cols-2">
      <div><dt className="text-muted">{t`Health`}</dt><dd><StatusPill label={healthLabel(adapter.health)} tone={healthTone(adapter.health)} /></dd></div>
      <div><dt className="text-muted">{t`Last health report`}</dt><dd>{adapter.health_at ? <RelativeTime date={adapter.health_at} /> : t`Never`}</dd></div>
      <div><dt className="text-muted">{t`Software`}</dt><dd>{adapter.software_version || t`Not reported`}</dd></div>
      <div><dt className="text-muted">{t`Firmware`}</dt><dd>{adapter.firmware || t`Not reported`}</dd></div>
    </dl>
    {binding ? <section className="grid gap-3" aria-label={t`Log bundle`}>
      <h3 className="title-section">{t`Log bundle`}</h3>
      <p className="text-sm text-muted">{t`Ask the adapter to send its recent logs. The file is private to staff, kept for 7 days and capped at 10 MB. Opening it is recorded in the audit log.`}</p>
      {rows.length > 1 ? <Field label={t`Target`}><select className="desk-input" value={binding.id} onChange={event => setPicked(event.target.value)}>
        {rows.map(row => <option key={row.id} value={row.id}>{label(row.target_type, row.machine_id, row.target_id, row.external_ref)}</option>)}</select></Field> : null}
      <button type="button" className="desk-button-primary justify-self-start" disabled={ask.isPending || !bundles} onClick={() => ask.mutate()}>{ask.isPending ? <><BoxArt size={16} mono />{t`Asking…`}</> : t`Request log bundle`}</button>
      {ask.isSuccess ? <LiveStatus className="text-sm text-muted">{t`Requested. It appears below when the adapter uploads it.`}</LiveStatus> : null}
      {ask.isError ? <p role="alert" className="text-sm text-danger">{adapterErrorMessage(ask.error)}</p> : null}
      {bundles ? <LoadedForm query={list} message={adapterErrorMessage}>{page => <ArtifactGallery rows={page.results ?? []} getUrl={mediaApi.artifactUrl} />}</LoadedForm> : null}
    </section> : <p className="text-sm text-muted">{t`No target on this adapter reports diagnostics.`}</p>}
  </div>;
}

const parseConfig = (text: string): Record<string, unknown> | null => {
  try { const value: unknown = JSON.parse(text); return value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : null; } catch { return null; }
};
const ackLabel = (row: ConfigVersion) => row.ack_outcome === "applied" ? t`Applied` : row.ack_outcome === "rejected" ? t`Rejected` : t`Waiting for the adapter`;

/** Starts from the config the adapter has now, so nothing can be pushed by accident: the button waits for a real change and then asks (screens-02b F13). */
function PushConfig({ adapterId, versions }: { adapterId: string; versions: ConfigVersion[] }) {
  const client = useQueryClient();
  const latest = [...versions].sort((a, b) => b.version - a.version)[0];
  const start = JSON.stringify(latest?.config ?? {}, null, 2);
  const [draft, setDraft] = useState<string | null>(null);
  const [asking, setAsking] = useState(false);
  const push = useMutation({ mutationFn: (config: Record<string, unknown>) => mediaApi.pushConfig(adapterId, config),
    onSuccess: async () => { await client.invalidateQueries({ queryKey: mediaKeys.configs(adapterId) }); setAsking(false); setDraft(null); } });
  const text = draft ?? start;
  const config = parseConfig(text);
  const changed = config !== null && JSON.stringify(config) !== JSON.stringify(latest?.config ?? {});
  useUnsavedWork(changed);
  return <form className="grid gap-2" onSubmit={event => { event.preventDefault(); if (changed) { push.reset(); setAsking(true); } }}>
    <Field label={t`New config (JSON object)`} hint={config ? undefined : t`That is not a JSON object.`}><textarea className="desk-input font-mono" rows={5} value={text} onChange={event => setDraft(event.target.value)} aria-invalid={!config} /></Field>
    <button type="submit" className="desk-button-primary justify-self-start" disabled={!changed || push.isPending}>{push.isPending ? <><BoxArt size={16} mono />{t`Pushing…`}</> : t`Push new version`}</button>
    <ConfirmDialog open={asking} title={t`Push this config?`} confirmLabel={t`Push new version`} pending={push.isPending} error={adapterError(push.error)}
      message={t`The adapter fetches it at its next check and replaces its current settings.`} onCancel={() => setAsking(false)} onConfirm={() => { if (config) push.mutate(config); }} />
  </form>;
}

/** The offline access cache status of each binding (never the digests) and the versioned config pushed to the adapter (decision 321f, g). */
export function AdapterOfflineConfig({ makerspaceId, adapter, locked = false }: { makerspaceId: number; adapter: AdapterSummary; locked?: boolean }) {
  const caches = adapter.bindings.filter(row => row.capabilities.includes("access.cache"));
  const label = useTargetLabel(makerspaceId, caches);
  const versions = useQuery({ queryKey: mediaKeys.configs(adapter.id), queryFn: () => mediaApi.configVersions(adapter.id) });
  return <div className="grid gap-6">
    <section className="grid gap-3" aria-label={t`Offline access`}>
      <h3 className="title-section">{t`Offline access`}</h3>
      <p className="text-sm text-muted">{t`A short-lived signed list of card digests lets a door or machine decide while offline. It holds no PINs and no personal data, and a revoked card disappears at the next sync.`}</p>
      {caches.length ? <ul className="grid gap-2">{caches.map(row => <li key={row.id} className="rounded-xl border border-line bg-panel p-3 text-sm">
        <p className="font-medium">{label(row.target_type, row.machine_id, row.target_id, row.external_ref)}</p>
        {row.offline_cache ? <p className="text-muted"><Trans>{ph({ entryCount: row.offline_cache.entry_count })} cards · last synced <RelativeTime date={row.offline_cache.issued_at} inline /></Trans>
          {" · "}{new Date(row.offline_cache.expires_at).getTime() < Date.now() ? <Trans>expired <RelativeTime date={row.offline_cache.expires_at} inline /></Trans> : <Trans>expires <RelativeTime date={row.offline_cache.expires_at} inline /></Trans>}</p> : <p className="text-muted">{t`Never synced.`}</p>}
      </li>)}</ul> : <p className="text-sm text-muted">{t`No target on this adapter uses an offline cache.`}</p>}
    </section>
    <section className="grid gap-3" aria-label={t`Config versions`}>
      <h3 className="title-section">{t`Config versions`}</h3>
      <p className="text-sm text-muted">{t`Settings the adapter fetches and confirms. Do not put passwords or tokens here; keep those on the adapter.`}</p>
      <LoadedForm query={versions} message={adapterErrorMessage}>{rows => <>
        {locked ? <UnitLimitNote /> : null}
        <fieldset disabled={locked} className="m-0 grid min-w-0 border-0 p-0"><PushConfig adapterId={adapter.id} versions={Array.isArray(rows) ? rows : []} /></fieldset>
        <ul className="grid gap-2" aria-label={t`Pushed versions`}>{(Array.isArray(rows) ? rows : []).map(row => <li key={row.id} className="flex flex-wrap items-center gap-3 rounded-xl border border-line bg-panel p-3 text-sm">
          <strong>{t`Version ${ph({ version: row.version })}`}</strong><StatusPill label={ackLabel(row)} tone={row.ack_outcome === "applied" ? "success" : row.ack_outcome === "rejected" ? "danger" : "warn"} />
          <span className="text-muted"><RelativeTime date={row.created_at} /></span>{row.ack_detail ? <span>{row.ack_detail}</span> : null}</li>)}</ul></>}</LoadedForm>
    </section>
  </div>;
}
