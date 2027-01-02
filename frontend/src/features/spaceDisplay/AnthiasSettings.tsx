import { ph, plural, t } from "@lingui/core/macro";
import { formatLocale } from "../../lib/format";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ActionControl, ErrorBlock, ErrorText, Field } from "../../components/ui";
import { isRetryable, placeFieldErrors, StructuredApiError } from "../../lib/api/errors";
import { toast } from "../../components/ui/toastStore";
import { anthiasApi, anthiasKeys, type AnthiasPlayer, type AnthiasTest } from "./anthiasApi";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { useUnsavedForm, useUnsavedWork } from "../../lib/unsavedWork";

const REASONS = (): Record<string, string> => ({
  invalid_host: t`Use http:// or https:// and a host, for example http://192.168.1.20.`,
  auth_failed: t`The player refused the username or password.`, unreachable: t`The player could not be reached.`,
  timeout: t`The player took too long to answer.`, dns_failed: t`That host name could not be found.`,
  blocked_address: t`That address is not allowed (loopback, link-local or cloud metadata).`,
  private_address: t`This deployment does not allow players on a private network.`,
  not_found: t`That host does not look like Anthias.`, no_link: t`A screen has no address yet. Create it as a screen link.`,
  http_error: t`The player answered with an error.`, bad_response: t`The player sent something unexpected.`,
  failed: t`The player did not answer as expected. Check the address, username and password.` });
export function reasonText(code: string) {
  const reasons = REASONS();
  return Object.prototype.hasOwnProperty.call(reasons, code) ? reasons[code] : reasons.failed;
}

function PlayerRow({ makerspaceId, player, onChanged }: { makerspaceId: number; player: AnthiasPlayer; onChanged: () => void }) {
  const [tested, setTested] = useState<AnthiasTest | null>(null);
  const [form, setForm] = useState<{ name: string; host_url: string; username: string; password: string } | null>(null);
  useUnsavedWork(form !== null && (form.name !== player.name || form.host_url !== player.host_url || form.username !== player.username || Boolean(form.password)));
  const update = useMutation({ mutationFn: ({ password, ...fields }: NonNullable<typeof form>) =>
    anthiasApi.update(makerspaceId, player.id, { ...fields, ...(password.trim() ? { password } : {}) }),
    onSuccess: () => { setForm(null); setTested(null); onChanged(); } });
  const errors = placeFieldErrors(update.error, ["name", "host_url", "username", "password"]);
  const test = useMutation({ mutationFn: () => anthiasApi.test(makerspaceId, player.id), onSuccess: (r) => { setTested(r); onChanged(); } });
  const sync = useMutation({ mutationFn: () => anthiasApi.sync(makerspaceId, player.id), onSuccess: onChanged });
  const remove = useMutation({ mutationFn: () => anthiasApi.remove(makerspaceId, player.id), onSuccess: result => {
    const remaining = result?.cleanup_failed_count ?? 0;
    if (remaining > 0) toast(plural(remaining, {
      one: "Player removed. Delete the remaining Space Works asset on the player.",
      other: "Player removed. Delete the # remaining Space Works assets on the player.",
    }), { tone: "error" });
    onChanged();
  } });
  const failed = [test, sync, remove].find(action => action.error);
  const busy = test.isPending || sync.isPending || remove.isPending || update.isPending;
  const status = player.status === "ok" ? t`In sync` : player.status === "error" ? t`Error: ${ph({ reasonText: reasonText(player.last_error) })}` : t`Not synced yet`;
  return <li className="grid gap-2 rounded-xl border border-line bg-panel p-4">
    <p className="flex flex-wrap items-baseline justify-between gap-2"><span className="font-semibold">{player.name}</span>
      <span className="break-all font-mono text-xs text-muted">{player.host_url}</span></p>
    <p className={`text-sm ${player.status === "error" ? "text-danger" : "text-muted"}`} role="status">{status}
      {player.last_synced_at ? ` · ${new Date(player.last_synced_at).toLocaleString(formatLocale())}` : ""}</p>
    {player.api_version ? <p className="text-xs text-muted">{t`Anthias ${ph({ anthiasVersion: player.anthias_version || "?" })}, API ${ph({ apiVersion: player.api_version })}`}</p> : null}
    {tested ? <LiveStatus className={`text-sm ${tested.ok ? "text-success-ink" : "text-danger"}`}>
      {tested.ok ? t`Connected. Anthias ${ph({ anthiasVersion: tested.anthias_version || "?" })}, API ${ph({ apiVersion: tested.api_version })}.` : reasonText(tested.reason)}</LiveStatus> : null}
    {failed ? <ErrorBlock error={failed.error} onRetry={busy ? undefined : () => failed.mutate()} /> : null}
    {form ? <form className="grid gap-3 sm:grid-cols-2" onSubmit={(event) => {
      event.preventDefault();
      if (!busy && form.name.trim() && form.host_url.trim()) update.mutate(form);
    }}>
      <Field label={t`Player name`} error={errors.on("name")}><input className="desk-input" maxLength={80} required disabled={busy}
        value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} /></Field>
      <Field label={t`Player address`} error={errors.on("host_url")}><input className="desk-input" inputMode="url" maxLength={200} required disabled={busy}
        value={form.host_url} onChange={(event) => setForm({ ...form, host_url: event.target.value })} /></Field>
      <Field label={t`Username (optional)`} error={errors.on("username")}><input className="desk-input" maxLength={80} autoComplete="off" disabled={busy}
        value={form.username} onChange={(event) => setForm({ ...form, username: event.target.value })} /></Field>
      <Field label={t`Password (optional)`} error={errors.on("password")}
        hint={t`Leave blank to keep the current password for this address. Enter a password if the address changes and the player requires one.`}>
        <input className="desk-input" type="password" autoComplete="new-password" maxLength={200} disabled={busy}
          value={form.password} onChange={(event) => setForm({ ...form, password: event.target.value })} /></Field>
      {errors.general ? <div className="sm:col-span-2"><ErrorText message={errors.general} /></div> : null}
      <div className="flex flex-wrap gap-2 sm:col-span-2">
        <button type="submit" className="desk-button-primary" disabled={busy || !form.name.trim() || !form.host_url.trim()}>{update.isPending ? t`Saving…` : t`Save player`}</button>
        <button type="button" className="desk-button" disabled={busy} onClick={() => { setForm(null); update.reset(); }}>{t`Cancel`}</button>
      </div>
    </form> : null}
    <div className="flex flex-wrap gap-2">
      {!form ? <ActionControl action={{ label: t`Edit player`, disabled: busy,
        onClick: () => setForm({ name: player.name, host_url: player.host_url, username: player.username, password: "" }) }} /> : null}
      <ActionControl action={{ label: t`Test connection`, pending: test.isPending, disabled: busy, onClick: () => test.mutate() }} />
      <ActionControl action={{ label: t`Sync now`, pending: sync.isPending, disabled: busy, onClick: () => sync.mutate() }} />
      <ActionControl action={{ label: t`Remove`, tone: "danger", pending: remove.isPending, disabled: busy, onClick: () => remove.mutate(),
        confirm: { title: t`Remove this player?`, message: t`Space Works removes this player from the space and tries to delete the web assets it created on the player.`, confirmLabel: t`Remove` } }} />
    </div>
  </li>;
}

/** Players this space registered. The password is write-only: it is stored encrypted and never shown again. */
export function AnthiasSettings({ makerspaceId, players, allowPrivate }: { makerspaceId: number; players: AnthiasPlayer[]; allowPrivate: boolean }) {
  const client = useQueryClient();
  const refresh = () => void client.invalidateQueries({ queryKey: anthiasKeys.players(makerspaceId) });
  const [form, setForm] = useState({ name: "", host_url: "", username: "", password: "" });
  useUnsavedForm(form);
  const add = useMutation({ mutationFn: () => anthiasApi.create(makerspaceId, form), onSuccess: () => { setForm({ name: "", host_url: "", username: "", password: "" }); refresh(); } });
  const errors = placeFieldErrors(add.error, ["name", "host_url", "username", "password"]);
  const invalidHost = add.error instanceof StructuredApiError && add.error.code === "invalid_host";
  return <div className="grid gap-3">
    <h3 className="text-base font-semibold">{t`Anthias players`}</h3>
    <p className="text-sm text-muted">{allowPrivate ? t`Players usually sit on your local network, for example http://192.168.1.20.` : t`This deployment only allows players on public addresses.`}
      {" "}{t`SpaceWorks keeps one web asset per screen on each player you choose.`}</p>
    <ul className="grid gap-3" aria-label={t`Anthias players`}>{players.map((p) => <PlayerRow key={p.id} makerspaceId={makerspaceId} player={p} onChanged={refresh} />)}</ul>
    <div className="grid gap-3 sm:grid-cols-2">
      <Field label={t`Player name`} error={errors.on("name")}><input className="desk-input" maxLength={80} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
      <Field label={t`Player address`} error={invalidHost ? add.error?.message : errors.on("host_url")} hint={t`Starts with http:// or https://, no path.`}><input className="desk-input" inputMode="url" value={form.host_url} onChange={(e) => setForm({ ...form, host_url: e.target.value })} /></Field>
      <Field label={t`Username (optional)`} error={errors.on("username")}><input className="desk-input" autoComplete="off" value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} /></Field>
      <Field label={t`Password (optional)`} error={errors.on("password")} hint={t`Stored encrypted. It is never shown again.`}><input className="desk-input" type="password" autoComplete="new-password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} /></Field>
    </div>
    {errors.general && !invalidHost ? <ErrorText message={errors.general} onRetry={isRetryable(add.error) ? () => add.mutate() : undefined} /> : null}
    <div><ActionControl primary action={{ label: t`Add player`, pending: add.isPending, disabled: !form.name.trim() || !form.host_url.trim(),
      disabledReason: t`Enter a name and an address.`, onClick: () => add.mutate() }} /></div>
  </div>;
}
