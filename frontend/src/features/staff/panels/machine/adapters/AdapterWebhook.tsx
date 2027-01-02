import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { Callout, ConfirmDialog, ErrorText, Field, RelativeTime, StatusPill } from "../../../../../components/ui";
import { LogoLoader } from "../../../../../components/LogoLoader";
import { isRetryable, StructuredApiError } from "../../../../../lib/api/errors";
import { adapterError, adapterErrorMessage } from "./adapterCopy";
import { adapterKeys, adaptersApi, type Webhook } from "./adaptersApi";
import { BoxArt } from "../../../../../components/BoxSpinner";
import { LiveStatus } from "../../../../../components/ui/LiveStatus";
import { UnitLimitNote } from "../../../units/unitLimit";
import { useUnsavedWork } from "../../../../../lib/unsavedWork";

/** The `whsec_` secret, shown exactly once after a save that created it or a rotation. */
function SecretReveal({ secret, onDone }: { secret: string; onDone: () => void }) {
  const [state, setState] = useState("");
  return <div className="grid gap-3 rounded-2xl border border-danger-line bg-panel p-4" role="group" aria-label={t`Webhook secret`}>
    <Callout size="inline" tone="warn" lead={t`Copy this secret now.`} body={t`It is shown once and cannot be read again. If you lose it, rotate it.`} />
    <label className="grid gap-1 text-sm font-semibold">{t`Signing secret`}<textarea className="desk-input min-h-16 w-full font-mono" readOnly value={secret} /></label>
    <div className="flex flex-wrap gap-2">
      <button type="button" className="desk-button" onClick={async () => {
        try { await navigator.clipboard.writeText(secret); setState(t`Copied. Clear your clipboard after use.`); } catch { setState(t`Copy unavailable. Select the secret and copy it by hand.`); }
      }}>{t`Copy secret`}</button>
      <button type="button" className="desk-button-primary" onClick={onDone}>{t`I've copied it`}</button></div>
    <LiveStatus className="text-sm text-muted">{state}</LiveStatus>
  </div>;
}

/** Optional push endpoint of an adapter: a content-free wake-up so the bridge need not poll. The work is still leased over the signed API. */
export function AdapterWebhook({ makerspaceId, adapterId, locked = false }: { makerspaceId: number; adapterId: string; locked?: boolean }) {
  const client = useQueryClient();
  const hook = useQuery({ queryKey: adapterKeys.webhook(makerspaceId, adapterId), queryFn: () => adaptersApi.webhook(adapterId), retry: false });
  const deliveries = useQuery({ queryKey: adapterKeys.deliveries(makerspaceId, adapterId), queryFn: () => adaptersApi.deliveries(adapterId), refetchInterval: 30_000, enabled: hook.isSuccess });
  const [url, setUrl] = useState<string | null>(null);
  const [names, setNames] = useState<boolean | null>(null);
  const [secret, setSecret] = useState("");
  const [asking, setAsking] = useState<"rotate" | "off" | null>(null);
  const current: Webhook | undefined = hook.data;
  const absent = hook.error instanceof StructuredApiError && hook.error.status === 404;
  const refresh = () => { void client.invalidateQueries({ queryKey: adapterKeys.webhook(makerspaceId, adapterId) }); void client.invalidateQueries({ queryKey: adapterKeys.deliveries(makerspaceId, adapterId) }); };
  /** The answer goes into the cache, without the secret that is shown once: a slow or failed reload must not bring the old address back (screens-02b-r3 F3). */
  const store = async ({ secret: _once, ...row }: Webhook) => {
    const key = adapterKeys.webhook(makerspaceId, adapterId);
    await client.cancelQueries({ queryKey: key });
    client.setQueryData<Webhook>(key, row);
  };
  const save = useMutation({ mutationFn: (body: { url: string; include_data: boolean }) => adaptersApi.setWebhook(adapterId, body),
    onSuccess: async (row, sent) => { await store(row); setUrl(now => now?.trim() === sent.url ? null : now); setNames(now => now === sent.include_data ? null : now); if (row.secret) setSecret(row.secret); refresh(); } });
  const rotate = useMutation({ mutationFn: () => adaptersApi.rotateWebhook(adapterId), onSuccess: async row => { await store(row); setAsking(null); if (row.secret) setSecret(row.secret); refresh(); } });
  const remove = useMutation({ mutationFn: () => adaptersApi.removeWebhook(adapterId), onSuccess: () => { setAsking(null); refresh(); } });
  const shownUrl = url ?? current?.url ?? "";
  const shownNames = names ?? current?.include_data ?? false;
  useUnsavedWork(shownUrl !== (current?.url ?? "") || shownNames !== (current?.include_data ?? false));
  const disabled = Boolean(current && !current.enabled);
  const ask = (what: "rotate" | "off") => { rotate.reset(); remove.reset(); setAsking(what); };
  // Only a 404 means "no webhook yet". Anything else is unknown, and a Create form over an existing webhook would replace it (F19).
  if (hook.isError && !absent && !current) return <ErrorText message={adapterErrorMessage(hook.error)} onRetry={isRetryable(hook.error) ? () => { void hook.refetch(); } : undefined} />;
  // Pending, not loading: offline nothing loads, and "Create webhook" may not show while one may exist (screens-02b-r2 F2).
  if (hook.isPending) return <LogoLoader label={t`Loading…`} size={48} className="min-h-16 py-3" />;
  return <div className="grid gap-5">
    <p className="text-sm text-muted">{t`A webhook only wakes the bridge up when work is waiting. It carries no member or job details, and the work is still fetched over the bridge's signed connection.`}</p>
    {secret ? <SecretReveal secret={secret} onDone={() => setSecret("")} /> : null}
    {disabled ? <Callout size="inline" tone="danger" lead={t`This webhook switched itself off.`} body={current?.disabled_reason || t`It failed ten times in a row.`}
      action={locked ? undefined : { label: t`Re-enable`, onClick: () => current && save.mutate({ url: current.url, include_data: current.include_data }) }} /> : null}
    {locked ? <UnitLimitNote /> : null}
    <fieldset disabled={locked} className="m-0 grid min-w-0 border-0 p-0"><form className="grid gap-3 rounded-2xl border border-line bg-panel p-4" aria-label={t`Webhook settings`}
      onSubmit={event => { event.preventDefault(); save.mutate({ url: shownUrl.trim(), include_data: shownNames }); }}>
      <div className="flex flex-wrap items-center gap-2"><h3 className="title-section flex-1">{t`Webhook`}</h3>
        {current ? <StatusPill label={disabled ? t`Switched off` : t`On`} tone={disabled ? "danger" : "success"} /> : null}</div>
      <Field label={t`Endpoint URL`} hint={t`Must be a public https address. Private and local addresses are refused.`}>
        <input className="desk-input" type="url" inputMode="url" required maxLength={500} placeholder="https://" value={shownUrl} onChange={event => setUrl(event.target.value)} /></Field>
      <label className="flex items-start gap-2 text-sm"><input type="checkbox" className="mt-1" checked={shownNames} onChange={event => setNames(event.target.checked)} />
        <span><strong>{t`Include capability and command names`}</strong><span className="block text-muted">{t`Names only, never parameters, members or files. Off by default.`}</span></span></label>
      {save.error ? <p role="alert" className="text-sm text-danger">{adapterErrorMessage(save.error)}</p> : null}
      <div className="flex flex-wrap gap-2">
        <button type="submit" className="desk-button-primary" disabled={!shownUrl.trim() || save.isPending}>{save.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : current ? t`Save webhook` : t`Create webhook`}</button>
        {current ? <button type="button" className="desk-button" onClick={() => ask("rotate")}>{t`Rotate secret`}</button> : null}
        {current && !disabled ? <button type="button" className="desk-button" onClick={() => ask("off")}>{t`Turn off`}</button> : null}
      </div>
      {absent ? <p className="text-sm text-muted">{t`No webhook yet. The bridge polls instead.`}</p> : null}
    </form></fieldset>
    {current ? <section className="grid gap-2" aria-label={t`Deliveries`}><h3 className="title-section">{t`Deliveries`}</h3>
      {deliveries.data?.results.length ? <ul className="grid gap-2">{deliveries.data.results.map(row => <li key={row.id} className="flex flex-wrap items-center gap-3 rounded-2xl border border-line bg-panel p-3">
        <div className="min-w-0 flex-1"><p className="font-semibold">{row.type}</p>
          <p className="text-sm text-muted"><RelativeTime date={row.created_at} />{` · ${row.attempts === 1 ? t`1 attempt` : t`${ph({ attempts: row.attempts })} attempts`}`}{row.last_status_code ? ` · ${t`HTTP ${ph({ lastStatusCode: row.last_status_code })}`}` : ""}{row.last_error ? ` · ${row.last_error}` : ""}</p></div>
        <StatusPill label={row.status === "delivered" ? t`Delivered` : row.status === "dead" ? t`Gave up` : t`Pending`} tone={row.status === "delivered" ? "success" : row.status === "dead" ? "danger" : "warn"} /></li>)}</ul>
        : !deliveries.data && deliveries.error ? <ErrorText message={adapterErrorMessage(deliveries.error)} resource={isRetryable(deliveries.error) ? t`the deliveries` : undefined}
          onRetry={isRetryable(deliveries.error) ? () => { void deliveries.refetch(); } : undefined} />
        : <p className="text-sm text-muted">{deliveries.isLoading ? t`Loading…` : t`Nothing has been sent yet.`}</p>}
    </section> : null}
    <ConfirmDialog open={asking === "rotate"} tone="danger" title={t`Rotate the signing secret?`} message={t`The old secret stops working at once. Put the new one on the bridge right after.`}
      confirmLabel={t`Rotate secret`} pending={rotate.isPending} error={adapterError(rotate.error)} onCancel={() => setAsking(null)} onConfirm={() => rotate.mutate()} />
    <ConfirmDialog open={asking === "off"} tone="danger" title={t`Turn off this webhook?`} message={t`The bridge polls for work instead. You can switch it on again here.`}
      confirmLabel={t`Turn off`} pending={remove.isPending} error={adapterError(remove.error)} onCancel={() => setAsking(null)} onConfirm={() => remove.mutate()} />
  </div>;
}
