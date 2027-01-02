import { formatCalendarDate } from "../../../lib/format";
import { parseIntegerDraft } from "../../../lib/integerDraft";
import { ph, plural, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { EmptyState, Field, ListRow, Modal, StatusPill } from "../../../components/ui";
import { StructuredApiError } from "../../../lib/api";
import { approveRenewal } from "../membershipPlansApi";
import { STANDING_LABELS, lifecycleApi, lifecycleKeys, standingTone, type WorklistRow } from "../membershipLifecycleApi";
import { LogoLoader } from "../../../components/LogoLoader";
import { BoxArt } from "../../../components/BoxSpinner";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { MemberEmailOffNote } from "../MemberEmailOffNote";
import { useUnsavedWork } from "../../../lib/unsavedWork";

const errorText = (error: unknown) => (error instanceof StructuredApiError ? error.message : t`That did not work. Try again.`);
const day = (value: string) => formatCalendarDate(value);

/** The renewal worklist (G16): who is due, a once-a-day nudge, and extend-by-hand (X17). */
export function RenewalDesk({ makerspaceId }: { makerspaceId: number }) {
  const client = useQueryClient();
  const worklist = useQuery({ queryKey: lifecycleKeys.worklist(makerspaceId), queryFn: () => lifecycleApi.worklist(makerspaceId) });
  const [selected, setSelected] = useState<number[]>([]);
  const [extending, setExtending] = useState<WorklistRow | null>(null);
  const [days, setDays] = useState("30");
  const extra = parseIntegerDraft(days, 1);
  const [reason, setReason] = useState("");
  useUnsavedWork(Boolean(extending) && reason !== "");
  const refresh = () => client.invalidateQueries({ queryKey: lifecycleKeys.worklist(makerspaceId) });
  const remind = useMutation({ mutationFn: () => lifecycleApi.remind(makerspaceId, selected), onSuccess: () => { setSelected([]); void refresh(); } });
  const extend = useMutation({
    mutationFn: (row: WorklistRow) => lifecycleApi.extend(row.id, { reason: reason.trim(), days: extra.value ?? Number.NaN }),
    onSuccess: () => { setExtending(null); setReason(""); void refresh(); },
  });
  const approve = useMutation({ mutationFn: (row: WorklistRow) => approveRenewal(row.desk.term_id), onSuccess: () => void refresh() });
  const toggle = (id: number) => setSelected((current) => current.includes(id) ? current.filter((value) => value !== id) : [...current, id]);
  const rows = worklist.data ?? [];
  return <section aria-label={t`Renewal desk`} className="grid gap-3">
    <p className="text-sm text-muted">{t`Members whose term ends in the next 30 days, who are in grace, or who lapsed recently. A reminder goes out at most once a day per member.`}</p>
    <MemberEmailOffNote makerspaceId={makerspaceId} family="members" />
    <div className="flex flex-wrap items-center gap-2">
      <button className="desk-button-primary" type="button" disabled={!selected.length || remind.isPending} onClick={() => remind.mutate()}>
        {remind.isPending ? <><BoxArt size={16} mono />{t`Sending…`}</> : selected.length ? plural(ph({ count: selected.length }), { one: "Remind # selected", other: "Remind # selected" }) : t`Remind selected`}
      </button>
      {remind.data ? <LiveStatus className="text-sm text-muted">{t`Sent ${ph({ sentCount: remind.data.sent.length })}; ${ph({ skippedCount: remind.data.skipped.length })} already reminded today or not due.`}</LiveStatus> : null}
    </div>
    {worklist.isLoading ? <LogoLoader label={t`Loading the worklist…`} size={48} className="min-h-16 py-3" /> : null}
    {worklist.isError ? <p role="alert" className="text-sm text-danger">{errorText(worklist.error)}</p> : null}
    {worklist.isSuccess && !rows.length ? <EmptyState message={t`Nobody is due for renewal right now.`} /> : null}
    {rows.map((row) => <ListRow key={row.id} title={row.name || row.email} identity={{ kind: "avatar", name: row.name || row.email, seed: String(row.id) }}
      meta={<>{t`${ph({ memberNumber: row.member_number ? `${row.member_number} · ` : "" })}${ph({ planName: row.desk.plan_name })} · ends ${ph({ day: day(row.desk.ends_at) })}`}</>}
      right={<div className="flex flex-wrap items-center gap-2">
        <StatusPill tone={standingTone(row.desk.standing)} label={STANDING_LABELS[row.desk.standing] ?? row.desk.standing} />
        {row.desk.reminded_today ? <StatusPill tone="neutral" label={t`Reminded today`} /> : null}
        <label className="flex min-h-11 items-center gap-2 text-sm">
          <input className="h-4 w-4" type="checkbox" checked={selected.includes(row.id)} disabled={row.desk.reminded_today}
            onChange={() => toggle(row.id)} aria-label={t`Select ${ph({ name: row.name || row.email })} for a reminder`} />{t`Remind`}</label>
        {row.desk.renewal_approval_pending ? <button className="desk-button" type="button" disabled={approve.isPending}
          aria-label={t`Approve the renewal of ${ph({ name: row.name || row.email })}`} onClick={() => approve.mutate(row)}>{t`Approve renewal`}</button> : null}
        <button className="desk-button" type="button" onClick={() => { extend.reset(); setReason(""); setDays("30"); setExtending(row); }}>{t`Extend`}</button>
      </div>} />)}
    {approve.error ? <p role="alert" className="text-sm text-danger">{errorText(approve.error)}</p> : null}
    {remind.error ? <p role="alert" className="text-sm text-danger">{errorText(remind.error)}</p> : null}
    <Modal open={Boolean(extending)} onClose={() => { if (!extend.isPending) setExtending(null); }} title={extending?.name ? t`Extend ${ph({ extendingName: extending.name })}` : t`Extend membership`}
      footer={<div className="flex flex-wrap justify-end gap-2">
        <button className="desk-button" type="button" onClick={() => setExtending(null)} disabled={extend.isPending}>{t`Cancel`}</button>
        <button className="desk-button-primary" type="button" disabled={extend.isPending || !reason.trim() || extra.value === null}
          onClick={() => extending && extend.mutate(extending)}>{extend.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Extend`}</button>
      </div>}>
      <div className="grid gap-3">
        <Field label={t`Extend by (days)`} error={extra.error ?? undefined}><input className="desk-input" inputMode="numeric" value={days} onChange={(event) => setDays(event.target.value)} /></Field>
        <Field label={t`Why?`} hint={t`Kept in the membership history and the audit log.`}>
          <textarea className="desk-input min-h-20" maxLength={500} value={reason} onChange={(event) => setReason(event.target.value)} />
        </Field>
        {extend.error ? <p role="alert" className="text-sm text-danger">{errorText(extend.error)}</p> : null}
      </div>
    </Modal>
  </section>;
}
