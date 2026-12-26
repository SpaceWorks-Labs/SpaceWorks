import { t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { staffRequest } from "../../../../lib/api";
import { LogoLoader } from "../../../../components/LogoLoader";
import { LiveStatus } from "../../../../components/ui/LiveStatus";
import { OptionalNumberInput } from "../../../../components/ui/NumberInput";
import { changedOnly } from "../../../../lib/keepTyped";
import { useServerDraft } from "../../../../lib/useServerDraft";

type Policy = { cert_reminder_days: number | null; reminder_lead_days: number | null; grace_days: number | null };
export function MachineReminderPolicy({ makerspaceId, machineTypeId , visible = true }: { visible?: boolean; makerspaceId: number; machineTypeId: number }) {
  const path = `/admin/makerspace/${makerspaceId}/machine-types/${machineTypeId}/policy`;
  const key = ["machine-policy", makerspaceId, machineTypeId];
  const client = useQueryClient();
  const query = useQuery({ queryKey: key, queryFn: () => staffRequest<Policy>(path) });
  const { value: draft, loaded, set: setDraft, saved } = useServerDraft<Policy>(query.data ?? { cert_reminder_days: null, reminder_lead_days: null, grace_days: null });
  const save = useMutation({ mutationFn: () => staffRequest<Policy>(path, { method: "PUT", body: JSON.stringify(changedOnly(draft, loaded)) }), onMutate: () => draft,
    onSuccess: async (_data, _sent, sent) => { await client.invalidateQueries({ queryKey: key }); saved(sent); } });
  if (!visible) return null;
  return <section className="rounded-xl border border-line bg-panel p-3">
    <h3 className="title-panel">{t`Reminder policy`}</h3><p className="my-2 text-sm text-muted">{t`Enable maintenance reminders in makerspace features and choose notification channels. Blank uses defaults; zero disables advance reminders.`}</p>
    {query.isLoading ? <LogoLoader label={t`Loading policy…`} size={48} className="min-h-16 py-3" /> : null}
    {query.isSuccess ? <form className="grid gap-2" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
      {([["reminder_lead_days", t`Maintenance lead days (default 7)`], ["grace_days", t`Overdue grace days (default 0)`]] as const).map(([field, label]) => <label key={field} className="grid gap-1 text-sm">{label}<OptionalNumberInput min={0} max={365} step={1} value={draft[field] ?? null} onChange={next => { save.reset(); setDraft({ ...draft, [field]: next }); }} /></label>)}
      <button className="desk-button-primary w-fit" disabled={save.isPending}>{save.isPending ? t`Saving…` : t`Save policy`}</button>{save.isSuccess ? <LiveStatus>{t`Policy saved.`}</LiveStatus> : null}
    </form> : null}
    {[query.error, save.error].map((error, index) => error instanceof Error ? <p className="text-sm text-danger" role="alert" key={index}>{error.message}</p> : null)}
  </section>;
}
