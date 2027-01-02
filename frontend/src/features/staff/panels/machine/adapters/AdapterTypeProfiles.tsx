import { t } from "@lingui/core/macro";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";

import { ErrorBlock, Field } from "../../../../../components/ui";
import { LoadedForm } from "../../../LoadedForm";
import { collectionResults, getMachineTypes, machineKeys } from "../../../machinesApi";
import { adapterErrorMessage } from "./adapterCopy";
import { adapterKeys, adaptersApi, type TypeProfile } from "./adaptersApi";
import { useSaveTypeProfile } from "./useSaveTypeProfile";
import { LogoLoader } from "../../../../../components/LogoLoader";
import { BoxArt } from "../../../../../components/BoxSpinner";
import { LiveStatus } from "../../../../../components/ui/LiveStatus";
import { parseIntegerDraft } from "../../../../../lib/integerDraft";
import { draftAfterSave } from "../../../../../lib/keepTyped";
import { UnitLimitNote, useUnitLimited } from "../../../units/unitLimit";
import { useUnsavedWork } from "../../../../../lib/unsavedWork";

const toMinutes = (value: string) => parseIntegerDraft(value, 1, 1440).value ?? undefined;

type Props = { makerspaceId: number; typeId: number; name: string };

/** Decision 2194: no form, and so no Save, until the stored profile is known, also offline. */
function TypeProfileForm(props: Props) {
  const profile = useQuery({ queryKey: adapterKeys.profile(props.makerspaceId, props.typeId), queryFn: () => adaptersApi.profile(props.makerspaceId, props.typeId) });
  return <LoadedForm query={profile} message={adapterErrorMessage}>{stored => <ProfileForm {...props} profile={stored} reloadError={profile.error} />}</LoadedForm>;
}

function ProfileForm({ makerspaceId, typeId, name, profile, reloadError }: Props & { profile: { config: TypeProfile; updated_at: string | null }; reloadError: unknown }) {
  const saved = profile.config;
  const [draft, setDraft] = useState<Partial<{ idle: string; longest: string; clear: boolean; filter: boolean }> | null>(null);
  // Only what was typed: every other field follows a reload.
  const stored = { idle: saved.auto_off_idle_minutes ? String(saved.auto_off_idle_minutes) : "", longest: saved.max_session_minutes ? String(saved.max_session_minutes) : "",
    clear: saved.require_area_clear ?? false, filter: saved.require_filter_ok ?? false };
  const form = { ...stored, ...draft };
  useUnsavedWork(JSON.stringify(form) !== JSON.stringify(stored));
  const edit = (patch: NonNullable<typeof draft>) => setDraft(now => ({ ...now, ...patch }));
  const bad = (value: string) => value.trim() !== "" && toMinutes(value) === undefined;
  const save = useSaveTypeProfile(makerspaceId, typeId);
  // The PUT replaces the whole profile, so limits this form does not show are sent back as stored,
  // and the server refuses it when a colleague saved after this page read it (screens-02b-r3 F1).
  const submit = () => save.mutate({ ...saved, auto_off_idle_minutes: toMinutes(form.idle), max_session_minutes: toMinutes(form.longest),
    require_area_clear: form.clear, require_filter_ok: form.filter, expected_updated_at: profile.updated_at }, { onSuccess: () => setDraft(now => draftAfterSave(now, draft)) });
  return <form className="grid gap-3" aria-label={t`Safety defaults for ${name}`} onSubmit={event => { event.preventDefault(); if (!bad(form.idle) && !bad(form.longest)) submit(); }}>
    <div className="grid gap-3 sm:grid-cols-2">
      <Field label={t`Switch off when idle for (minutes)`} hint={t`Empty means no automatic switch-off.`} error={bad(form.idle) ? t`Use a whole number from 1 to 1440.` : undefined}>
        <input className="desk-input" inputMode="numeric" value={form.idle} onChange={event => edit({ idle: event.target.value })} /></Field>
      <Field label={t`Longest session (minutes)`} hint={t`Empty means no limit.`} error={bad(form.longest) ? t`Use a whole number from 1 to 1440.` : undefined}>
        <input className="desk-input" inputMode="numeric" value={form.longest} onChange={event => edit({ longest: event.target.value })} /></Field>
    </div>
    <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={form.clear} onChange={event => edit({ clear: event.target.checked })} />{t`Work area must be confirmed clear before it starts`}</label>
    <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={form.filter} onChange={event => edit({ filter: event.target.checked })} />{t`Filter must be healthy before it starts`}</label>
    <p className="text-sm text-muted">{t`These defaults apply to machines of this type in this space. An adapter target can override them in its own safety settings.`}</p>
    {save.isError || reloadError ? <p role="alert" className="text-sm text-danger">{adapterErrorMessage(save.error ?? reloadError)}</p> : null}
    {save.isSuccess && !draft ? <LiveStatus className="text-sm text-muted">{t`Saved.`}</LiveStatus> : null}
    <button type="submit" className="desk-button-primary justify-self-start" disabled={save.isPending}>{save.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Save defaults`}</button>
  </form>;
}

/** Safety defaults per machine type, in the adapters area ("Machine types" tab): every adapter target on that type's machines inherits them. */
export function AdapterTypeProfiles({ makerspaceId }: { makerspaceId: number }) {
  const types = useQuery({ queryKey: machineKeys.types(makerspaceId), queryFn: () => getMachineTypes(makerspaceId) });
  const rows = collectionResults(types.data);
  const limited = useUnitLimited(makerspaceId);
  return <div className="grid gap-3">
    <p className="text-sm text-muted">{t`Set safety defaults once per kind of machine. Each adapter target on a machine of that type follows them unless it overrides a value.`}</p>
    {types.isLoading ? <LogoLoader label={t`Loading…`} size={48} className="min-h-16 py-3" /> : null}
    <ErrorBlock error={types.error} resource={t`machine types`} onRetry={() => { void types.refetch(); }} />
    {types.isSuccess && !rows.length ? <p className="text-sm text-muted">{t`No machine types yet.`}</p> : null}
    {limited && rows.length ? <UnitLimitNote /> : null}
    {rows.map(row => <details key={row.id} className="rounded-2xl border border-line bg-panel p-4"><summary className="cursor-pointer font-semibold">{row.name}</summary>
      <fieldset disabled={limited} className="m-0 mt-3 min-w-0 border-0 p-0"><TypeProfileForm makerspaceId={makerspaceId} typeId={row.id} name={row.name} /></fieldset></details>)}
  </div>;
}
