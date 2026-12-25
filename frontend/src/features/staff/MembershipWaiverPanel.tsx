import { ph, plural, t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ActionControl, Field } from "../../components/ui";
import { staffRequest } from "../../lib/api";
import { Panel } from "./panels/shared";
import { LogoLoader } from "../../components/LogoLoader";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { useServerDraft } from "../../lib/useServerDraft";

type Waiver = { has_waiver: boolean; version?: string; body?: string };

export function MembershipWaiverPanel({ makerspaceId }: { makerspaceId: number }) {
  const current = useQuery({ queryKey: ["members", makerspaceId, "waiver"], queryFn: () => staffRequest<Waiver>(`/admin/makerspaces/${makerspaceId}/waiver`) });
  return <Panel title={t`Current waiver`}>
    {current.isPending ? <LogoLoader label={t`Loading current waiver…`} size={48} className="min-h-16 py-3" /> : null}
    {current.isError ? <p role="alert" className="text-sm text-danger">{current.error.message}</p> : null}
    {current.data ? <WaiverForm key={makerspaceId} makerspaceId={makerspaceId} current={current.data} /> : null}
  </Panel>;
}

/** Sends the current version's notice again, to those who have not accepted it (once in 24 hours). */
function RemindUnsigned({ makerspaceId }: { makerspaceId: number }) {
  const remind = useMutation({ mutationFn: () => staffRequest<Waiver & { reminded: number }>(`/admin/makerspaces/${makerspaceId}/waiver`, { method: "PUT", body: JSON.stringify({ remind: true }) }) });
  const queued = remind.data ? plural(ph({ count: remind.data.reminded }), { one: "Reminder queued for # member.", other: "Reminder queued for # members." }) : "";
  return <>
    <ActionControl action={{ label: t`Remind unsigned members`, pending: remind.isPending, pendingLabel: t`Sending…`, disabled: remind.isSuccess, disabledReason: queued,
      confirm: { title: t`Remind unsigned members?`, message: t`Active members who have not accepted this version get a notice.`, confirmLabel: t`Send reminder` },
      onClick: () => remind.mutate() }} />
    {remind.isSuccess ? <LiveStatus className="w-full text-sm text-success-ink">{queued}</LiveStatus> : null}
    {remind.isError ? <p role="alert" className="w-full text-sm text-danger">{remind.error.message}</p> : null}
  </>;
}

function WaiverForm({ makerspaceId, current }: { makerspaceId: number; current: Waiver }) {
  const client = useQueryClient();
  const form = useServerDraft({ version: current.version ?? "", body: current.body ?? "" });
  const { version, body } = form.value;
  const save = useMutation({
    mutationFn: (clear: boolean) => staffRequest(`/admin/makerspaces/${makerspaceId}/waiver`, { method: "PUT", body: JSON.stringify(clear ? { clear: true } : { version: version.trim(), body: body.trim() }) }),
    onMutate: () => form.value,
    onSuccess: async (_data, cleared, sent) => { await client.invalidateQueries({ queryKey: ["members", makerspaceId] }); if (!cleared) form.saved(sent); },
  });
  return <div className="grid gap-2">
    {!current.has_waiver ? <p className="text-sm text-muted">{t`No active waiver.`}</p> : <p className="text-sm text-muted">{t`Publishing a new version requires members to accept it again. Choose a new version label.`}</p>}
    <Field label={t`Waiver version`}><input className="desk-input" maxLength={64} value={version} onChange={(event) => form.set({ version: event.target.value, body })} /></Field>
    <Field label={t`Waiver text`}><textarea className="desk-input min-h-28" value={body} onChange={(event) => form.set({ version, body: event.target.value })} /></Field>
    <div className="flex flex-wrap gap-2"><ActionControl primary action={{ label: t`Publish waiver`, pending: save.isPending, pendingLabel: t`Saving…`,
        disabled: !version.trim() || !body.trim() || version.trim() === current.version,
        disabledReason: !version.trim() || !body.trim() ? t`Enter a version and the waiver text.` : t`Choose a new version label first.`,
        confirm: { title: t`Publish this waiver?`, message: current.has_waiver ? t`Everyone must accept the new version. Until they do, members show as needing to accept it.` : t`Members are asked to accept this waiver from now on.`, confirmLabel: t`Publish waiver` },
        onClick: () => save.mutate(false) }} />
      {current.has_waiver ? <RemindUnsigned makerspaceId={makerspaceId} /> : null}
      {current.has_waiver ? <ActionControl action={{ label: t`Deactivate waiver`, tone: "danger", disabled: save.isPending,
        confirm: { title: t`Deactivate the waiver?`, message: t`New members join without accepting a waiver. Acceptances already given stay on record. Publish a waiver again to turn it back on.`, confirmLabel: t`Deactivate waiver` },
        onClick: () => save.mutate(true) }} /> : null}</div>
    {save.isError ? <p role="alert" className="text-sm text-danger">{save.error.message}</p> : null}
  </div>;
}
