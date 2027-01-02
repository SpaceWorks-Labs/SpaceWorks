import { t } from "@lingui/core/macro";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";

import { BoxArt } from "../../../../../components/BoxSpinner";
import { LoadedForm } from "../../../LoadedForm";
import { adapterErrorMessage } from "../adapters/adapterCopy";
import { adapterKeys, adaptersApi, type TypeProfile } from "../adapters/adaptersApi";
import { useSaveTypeProfile } from "../adapters/useSaveTypeProfile";
import { parseIntegerDraft } from "../../../../../lib/integerDraft";
import { draftAfterSave } from "../../../../../lib/keepTyped";
import { ReadOnlyStep, yesNo } from "./ReadOnlyStep";
import { useReportUnsaved } from "./unsavedStep";
import type { StepProps } from "./wizardTypes";
import { LiveStatus } from "../../../../../components/ui/LiveStatus";

const minutes = (value: string) => parseIntegerDraft(value, 1, 1440).value ?? undefined;

type Form = { idle: string; longest: string; clear: boolean; filter: boolean };
type Profile = { config: TypeProfile; updated_at: string | null };

function SafetyForm({ ctx, profile }: StepProps & { profile: Profile }) {
  const typeId = ctx.machineType!.id;
  const suggested = ctx.prefill?.safety ?? ctx.spec?.safety;
  const saved = profile.config;
  // Only what was typed: every other field follows a reload (screens-02b-r2 F3).
  const [draft, setDraft] = useState<Partial<Form> | null>(null);
  const hint = profile.updated_at ? undefined : suggested;
  const stored: Form = { idle: String(saved.auto_off_idle_minutes ?? hint?.idle_auto_off_minutes ?? ""), longest: String(saved.max_session_minutes ?? hint?.max_session_minutes ?? ""),
    clear: saved.require_area_clear ?? hint?.area_clear_required ?? false, filter: saved.require_filter_ok ?? hint?.filter_ok_required ?? false };
  const suggesting = !profile.updated_at && (stored.idle !== "" || stored.longest !== "" || stored.clear || stored.filter);
  const form: Form = { ...stored, ...draft };
  const bad = (value: string) => value.trim() !== "" && minutes(value) === undefined;
  const save = useSaveTypeProfile(ctx.makerspaceId, typeId);
  // The PUT replaces the whole profile, so limits this form does not show (laser power, time on) are sent back as stored,
  // and the server refuses it when a colleague saved after this page read it (screens-02b-r3 F1).
  const submit = () => save.mutate({ ...saved, auto_off_idle_minutes: minutes(form.idle), max_session_minutes: minutes(form.longest),
    require_area_clear: form.clear, require_filter_ok: form.filter, expected_updated_at: profile.updated_at }, { onSuccess: () => setDraft(now => draftAfterSave(now, draft)) });
  const edit = (patch: Partial<Form>) => { save.reset(); setDraft(now => ({ ...now, ...patch })); };
  // A suggestion on screen protects nobody until it is stored, so leaving asks (screens-02b-r2 F4).
  useReportUnsaved(draft !== null || suggesting);
  return <form className="grid gap-3" onSubmit={event => { event.preventDefault(); if (!bad(form.idle) && !bad(form.longest)) submit(); }}>
    <p className="text-sm text-muted">{t`Defaults for every adapter target on machines of this type. A single target can override them.`}</p>
    {suggesting ? <p className="text-sm text-muted">{t`These are the template's suggestions. Save to keep them.`}</p> : null}
    <div className="grid gap-3 sm:grid-cols-2">
      <label className="grid gap-1 text-sm">{t`Switch off when idle for (minutes)`}<input className="desk-input" inputMode="numeric" value={form.idle} onChange={event => edit({ idle: event.target.value })} />
        {bad(form.idle) ? <span className="text-xs text-danger">{t`Use a whole number from 1 to 1440.`}</span> : null}</label>
      <label className="grid gap-1 text-sm">{t`Longest session (minutes)`}<input className="desk-input" inputMode="numeric" value={form.longest} onChange={event => edit({ longest: event.target.value })} />
        {bad(form.longest) ? <span className="text-xs text-danger">{t`Use a whole number from 1 to 1440.`}</span> : null}</label>
    </div>
    <label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" checked={form.clear} onChange={event => edit({ clear: event.target.checked })} />{t`Work area must be confirmed clear before it starts`}</label>
    <label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" checked={form.filter} onChange={event => edit({ filter: event.target.checked })} />{t`Filter must be healthy before it starts`}</label>
    {save.isError ? <p role="alert" className="text-sm text-danger">{adapterErrorMessage(save.error)}</p> : null}
    {save.isSuccess && !draft ? <LiveStatus className="text-sm text-success-ink">{t`Saved.`}</LiveStatus> : null}
    <div><button type="submit" className="desk-button-primary min-h-11" disabled={save.isPending}>{save.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Save safety defaults`}</button></div>
  </form>;
}

/** Decision 2194: no form, and so no Save, until the stored profile is known; saving blanks would switch the checks off. */
function SafetyDefaults({ ctx }: StepProps) {
  const typeId = ctx.machineType!.id;
  const profile = useQuery({ queryKey: adapterKeys.profile(ctx.makerspaceId, typeId), queryFn: () => adaptersApi.profile(ctx.makerspaceId, typeId) });
  return <LoadedForm query={profile} message={adapterErrorMessage}>{saved => <SafetyForm ctx={ctx} profile={saved} />}</LoadedForm>;
}

/** Step 8: the adapter safety profile (`adapter-profile` PUT) when device adapters are available, otherwise the template values as notes. */
export function StepSafety({ ctx }: StepProps) {
  if (ctx.printerAdapter) return <SafetyDefaults ctx={ctx} />;
  const safety = ctx.prefill?.safety ?? ctx.spec?.safety;
  return <ReadOnlyStep intro={t`Device adapters are not available here, so these safety values are notes only. Staff apply them by hand.`}
    rows={safety ? [[t`Switch off when idle (minutes)`, String(safety.idle_auto_off_minutes ?? "-")], [t`Longest session (minutes)`, String(safety.max_session_minutes ?? "-")],
      [t`Area confirmed clear first`, yesNo(safety.area_clear_required)], [t`Filter healthy first`, yesNo(safety.filter_ok_required)]] : []} />;
}
