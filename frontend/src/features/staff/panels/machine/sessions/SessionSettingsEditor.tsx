import { t } from "@lingui/core/macro";
import { useId } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { fetchSessionSettings, saveSessionSettings, sessionErrorMessage, sessionKeys } from "../../../../machine-sessions/api";
import { useServerDraft } from "../../../../../lib/useServerDraft";
import { UnitLimitNote, useUnitLimited } from "../../../units/unitLimit";
import { errorCode } from "../machineJobsApi";
import { LogoLoader } from "../../../../../components/LogoLoader";
import { BoxArt } from "../../../../../components/BoxSpinner";
import { LiveStatus } from "../../../../../components/ui/LiveStatus";
import { parseIntegerDraft } from "../../../../../lib/integerDraft";
import { boxText, shownBoxText } from "../../../../../lib/typedNumber";

const READ_ONLY = (): Record<string, string> => ({
  setting_not_delegated: t`Only the Space Manager, or a manager they have handed this setting to, can change it.`,
  setting_locked: t`The Space Manager has locked this setting, so only they can change it.`,
});

/** Per-type machine-session setting (#158.5): how long a session may run before it stops itself. */
export function SessionSettingsEditor({ makerspaceId, machineTypeId, visible = true }: { makerspaceId: number; machineTypeId: number; visible?: boolean }) {
  const id = useId();
  const client = useQueryClient();
  const query = useQuery({ queryKey: sessionKeys.settings(makerspaceId, machineTypeId), enabled: visible,
    queryFn: () => fetchSessionSettings(makerspaceId, machineTypeId) });
  const save = useMutation({ mutationFn: (minutes: number) => saveSessionSettings(makerspaceId, machineTypeId, minutes),
    onSuccess: data => client.setQueryData(sessionKeys.settings(makerspaceId, machineTypeId), data) });
  const { value: minutes, set: setMinutes, saved } = useServerDraft(query.data ? String(query.data.session_max_minutes) : "");
  const longest = parseIntegerDraft(minutes, 5, 1440);
  const limited = useUnitLimited(makerspaceId, visible); // the limit holds for the machines of every unit
  if (!visible) return null;
  const lock = READ_ONLY()[errorCode(save.error) ?? ""];
  return <section className="rounded-xl border border-line bg-panel p-3" aria-labelledby={`${id}-title`}>
    <h3 id={`${id}-title`} className="title-panel">{t`Machine sessions`}</h3>
    <p className="my-2 text-sm text-muted">{t`A session nobody stops ends by itself after this long, at check-out or at closing time, and waits for a staff check.`}</p>
    {limited ? <UnitLimitNote /> : null}
    {query.isLoading ? <LogoLoader label={t`Loading session settings…`} size={48} className="min-h-16 py-3" /> : null}
    {query.data ? <form className="flex flex-wrap items-end gap-3" onSubmit={event => { event.preventDefault(); if (longest.value !== null) save.mutate(longest.value, { onSuccess: () => saved(minutes) }); }}>
      <label className="grid gap-1 text-sm">{t`Longest session (minutes)`}<input className="desk-input w-40" type="number" min={5} max={1440} required value={shownBoxText(minutes)}
          onChange={event => setMinutes(boxText(event.target))} disabled={save.isPending || Boolean(lock) || limited} />
        {longest.error ? <span className="text-danger">{longest.error}</span> : null}</label>
      {!lock && !limited ? <button className="desk-button-primary" disabled={save.isPending || longest.value === null}>{save.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Save`}</button> : null}
    </form> : null}
    {save.isSuccess ? <LiveStatus className="mt-2 text-sm">{t`Session setting saved.`}</LiveStatus> : null}
    {lock ? <LiveStatus className="mt-2 text-sm">{lock}</LiveStatus> : null}
    {query.error ? <p role="alert" className="mt-2 text-sm text-danger">{sessionErrorMessage(query.error)}</p> : null}
    {save.error && !lock ? <p role="alert" className="mt-2 text-sm text-danger">{sessionErrorMessage(save.error)}</p> : null}
  </section>;
}
