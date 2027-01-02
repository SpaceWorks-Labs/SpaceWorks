import { Trans } from "@lingui/react/macro";
import { ph, plural, t } from "@lingui/core/macro";
import { ErrorBlock, Field, ListRow, RelativeTime, SettingsRow, StatusPill } from "../../../components/ui";
import { toast } from "../../../components/ui/toastStore";
import { SettingsLayout } from "../../../components/layouts";
import { inventoryQueryState } from "./inventoryPresentation";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { staffRequest } from "../../../lib/api";
import { Pagination } from "../../../components/ui/Pagination";
import { usePaginatedQuery } from "../../../lib/usePaginatedQuery";
import { BoxArt } from "../../../components/BoxSpinner";
import { isRetryable } from "../../../lib/api/errors";
import { NumberInput, OptionalNumberInput } from "../../../components/ui/NumberInput";
import { changedOnly, draftText } from "../../../lib/keepTyped";
import { useServerDraft } from "../../../lib/useServerDraft";
import { useUnitLimited, WholeSpaceFieldset } from "../units/unitLimit";

type Policy = { blind_default: boolean; variance_threshold: number | null };
type Schedule = { id: number; name: string; next_due: string; interval_days: number; blind: boolean; is_active: boolean };

export function StocktakeDiscipline({ makerspaceId }: { makerspaceId: number }) {
  const client = useQueryClient();
  const limited = useUnitLimited(makerspaceId);
  const base = `/admin/makerspace/${makerspaceId}`;
  const policy = useQuery({ queryKey: ["stocktake-policy", makerspaceId], queryFn: () => staffRequest<Policy>(`${base}/stocktake-policy`) });
  const schedules = usePaginatedQuery<Schedule>({ key: ["stocktake-schedules", makerspaceId], path: `${base}/stocktake-schedules`, resetKey: String(makerspaceId) });
  const { value: draft, loaded, set: setDraft, saved, reset } = useServerDraft<Policy>(policy.data ?? { blind_default: false, variance_threshold: null });
  // line-web-04b r6: blank means every count is approved; unreadable text or a part number is refused, never read as blank.
  const thresholdBad = draft.variance_threshold !== null && !(Number.isInteger(draft.variance_threshold) && draft.variance_threshold >= 0);
  const [name, setName] = useState(() => t`Cycle count`);
  const [days, setDays] = useState(30);
  const [due, setDue] = useState("");
  const save = useMutation({ mutationFn: () => staffRequest(`${base}/stocktake-policy`, { method: "PUT", body: JSON.stringify(changedOnly(draft, loaded)) }), onMutate: () => draft, onSuccess: async (_data, _sent, sent) => { toast(t`Count policy saved.`); await client.invalidateQueries({ queryKey: ["stocktake-policy", makerspaceId] }); saved(sent); } });
  const create = useMutation({ mutationFn: () => staffRequest(`${base}/stocktake-schedules`, { method: "POST", body: JSON.stringify({ name, interval_days: days, next_due: due, blind: draft.blind_default }) }), onSuccess: () => { setName(t`Cycle count`); setDays(30); setDue(""); toast(t`Count schedule updated.`); client.invalidateQueries({ queryKey: ["stocktake-schedules", makerspaceId] }); } });
  const toggle = useMutation({ mutationFn: (row: Schedule) => staffRequest(`${base}/stocktake-schedules/${row.id}`, { method: "PATCH", body: JSON.stringify({ is_active: !row.is_active }) }), onSuccess: () => { toast(t`Count schedule updated.`); client.invalidateQueries({ queryKey: ["stocktake-schedules", makerspaceId] }); } });
  return <SettingsLayout header={{ title: t`Count policy and schedule`, subtitle: t`Choose how counts are checked and when the next one is due.` }} state={inventoryQueryState(policy, "count policy")}
    sections={[{ id: "policy", title: t`Count policy`, rows: <WholeSpaceFieldset makerspaceId={makerspaceId}>
      <SettingsRow label={t`Blind counts by default`} helper={t`Counters enter what they find without seeing expected quantities.`}><label className="flex min-h-11 items-center gap-2"><input type="checkbox" checked={draft.blind_default} onChange={event => setDraft({ ...draft, blind_default: event.target.checked })} />{t`Blind counts by default`}</label></SettingsRow>
      <SettingsRow label={t`Variance threshold`} helper={t`Leave blank to require approval for every count.`}><Field label={t`Variance units allowed without approval`} error={thresholdBad ? t`Enter a whole number.` : undefined}><OptionalNumberInput min={0} step={1} value={draft.variance_threshold} onChange={next => setDraft({ ...draft, variance_threshold: next })} /></Field></SettingsRow>
    </WholeSpaceFieldset>, save: { dirty: draftText(draft) !== draftText(loaded), pending: save.isPending, disabled: !policy.data || limited || thresholdBad, onSave: () => { if (!thresholdBad) save.mutate(); }, onDiscard: reset, error: save.error?.message } },
    { id: "schedules", title: t`Schedules`, rows: <WholeSpaceFieldset makerspaceId={makerspaceId}><div className="grid gap-6">
      <form className="grid gap-4" onSubmit={event => { event.preventDefault(); create.mutate(); }}>
        <SettingsRow label={t`Next count`}><Field label={t`Count name`}><input required className="desk-input" value={name} onChange={event => setName(event.target.value)} /></Field></SettingsRow>
        <SettingsRow label={t`Repeat interval`}><Field label={t`Days between counts`}><NumberInput required min={1} className="desk-input" value={days} onChange={next => setDays(next)} /></Field></SettingsRow>
        <SettingsRow label={t`Start date`}><Field label={t`First count due`}><input required type="date" className="desk-input" value={due} onChange={event => setDue(event.target.value)} /></Field></SettingsRow>
        <button className="desk-button" disabled={create.isPending}>{create.isPending ? <><BoxArt size={16} mono />{t`Scheduling…`}</> : t`Schedule count`}</button>
        {create.error ? <ErrorBlock error={create.error} /> : null}
      </form>
      {schedules.results.map(row => <ListRow key={row.id} title={row.name} meta={<><Trans>Due <RelativeTime date={row.next_due} inline /></Trans> · {plural(ph({ intervalDays: row.interval_days }), { one: "Every day", other: "Every # days" })}</>}
        right={<div className="flex flex-wrap items-center gap-2"><StatusPill label={row.is_active ? t`Active` : t`Paused`} tone={row.is_active ? "success" : "neutral"} /><button className="desk-button-ghost" disabled={toggle.isPending} onClick={() => toggle.mutate(row)}>{toggle.isPending && toggle.variables?.id === row.id ? t`Updating…` : row.is_active ? t`Pause schedule` : t`Enable schedule`}</button></div>} />)}
      <Pagination page={schedules.page} totalPages={schedules.totalPages} count={schedules.count} pageSize={schedules.pageSize} onChange={schedules.setPage} />
      {schedules.error ? <ErrorBlock error={schedules.error} resource={t`schedules`} onRetry={isRetryable(schedules.error) ? () => { void schedules.refetch(); } : undefined} /> : null}{toggle.error ? <ErrorBlock error={toggle.error} /> : null}
    </div></WholeSpaceFieldset> }]} />;
}
