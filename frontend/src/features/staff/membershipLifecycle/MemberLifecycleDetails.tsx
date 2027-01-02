import { formatDate } from "../../../lib/format";
import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ErrorBlock, Field, StatusPill } from "../../../components/ui";
import { StructuredApiError } from "../../../lib/api";
import { LogoLoader } from "../../../components/LogoLoader";
import { lifecycleApi, lifecycleKeys, type MemberRecord } from "../membershipLifecycleApi";
import { MembershipTimeline } from "./MembershipTimeline";
import { MemberUnitField } from "../units/MemberUnitField";
import { MemberGroupingsField } from "../groupings/MemberGroupingsField";
import { useUnsavedWork } from "../../../lib/unsavedWork";

const errorText = (error: unknown) => (error instanceof StructuredApiError ? error.message : t`That did not work.`);
const on = (features: string[], key: string) => features.includes(`membership.${key}`);

const RECORD_FIELDS = ["state_code", "gstin", "staff_notes"] as const;
type RecordDraft = Partial<Record<typeof RECORD_FIELDS[number], string>>;

/** Decision 2194: the form exists only once the stored values are on screen, so a save can never blank them. */
function RecordForm({ membershipId }: { membershipId: number }) {
  const record = useQuery({ queryKey: lifecycleKeys.member(membershipId, "record"), queryFn: () => lifecycleApi.record(membershipId) });
  if (record.data) return <RecordFields key={membershipId} membershipId={membershipId} record={record.data} />;
  return record.isError ? <ErrorBlock error={record.error} resource={t`the member record`} onRetry={() => { void record.refetch(); }} />
    : <LogoLoader label={t`Loading the member record…`} size={48} className="min-h-16 py-3" />;
}

function RecordFields({ membershipId, record }: { membershipId: number; record: MemberRecord }) {
  const client = useQueryClient();
  const masked = Boolean(record.pii_masked);
  // Only what was typed; everything else keeps following the stored record.
  const [draft, setDraft] = useState<RecordDraft>({});
  const form = { state_code: record.state_code, gstin: record.gstin, staff_notes: record.staff_notes, ...draft };
  const changes: RecordDraft = Object.fromEntries(RECORD_FIELDS.filter((key) => draft[key] !== undefined && draft[key] !== record[key]).map((key) => [key, draft[key]]));
  const changed = Object.keys(changes).length > 0;
  useUnsavedWork(changed);
  const save = useMutation({ mutationFn: (input: RecordDraft) => lifecycleApi.saveRecord(membershipId, input),
    onSuccess: (data, sent) => {
      client.setQueryData(lifecycleKeys.member(membershipId, "record"), data);
      setDraft((current) => Object.fromEntries(RECORD_FIELDS.filter((key) => current[key] !== undefined && current[key] !== sent[key]).map((key) => [key, current[key]])));
    } });
  const set = (key: keyof typeof form, value: string) => setDraft((current) => ({ ...current, [key]: value }));
  const source = record.source;
  const memberNumber = record.member_number || "—";
  const about = <p className="text-sm text-muted sm:col-span-2">{source ? t`Member number ${memberNumber} · joined via ${source}` : t`Member number ${memberNumber} · joined via unknown`}</p>;
  if (masked) return <div className="grid gap-2">{about}<p className="text-sm text-muted">{t`The state code, GSTIN and staff notes are hidden from your role, so they can't be changed here.`}</p></div>;
  return <form className="grid gap-2 sm:grid-cols-2" aria-label={t`Member record`} onSubmit={(event) => { event.preventDefault(); if (changed && !save.isPending) save.mutate(changes); }}>
    {about}
    <Field label={t`State code`} hint={t`Two digits, e.g. 29.`}><input className="desk-input" maxLength={2} inputMode="numeric" value={form.state_code} onChange={(event) => set("state_code", event.target.value)} /></Field>
    <Field label={t`GSTIN`}><input className="desk-input" maxLength={15} value={form.gstin} onChange={(event) => set("gstin", event.target.value.toUpperCase())} /></Field>
    <Field label={t`Staff notes`} hint={t`Staff only; never shown to the member.`} className="sm:col-span-2">
      <textarea className="desk-input min-h-20" maxLength={4000} value={form.staff_notes} onChange={(event) => set("staff_notes", event.target.value)} />
    </Field>
    <div><button className="desk-button-primary" type="submit" disabled={save.isPending || !changed}>{save.isPending ? t`Saving…` : t`Save record`}</button></div>
    {save.error ? <p role="alert" className="text-sm text-danger sm:col-span-2">{errorText(save.error)}</p> : null}
  </form>;
}

function TitleChips({ membershipId, makerspaceId }: { membershipId: number; makerspaceId: number }) {
  const client = useQueryClient();
  const key = lifecycleKeys.member(membershipId, "titles");
  const assigned = useQuery({ queryKey: key, queryFn: () => lifecycleApi.memberTitles(membershipId) });
  const titles = useQuery({ queryKey: lifecycleKeys.titles(makerspaceId), queryFn: () => lifecycleApi.titles(makerspaceId) });
  const [titleId, setTitleId] = useState("");
  const assign = useMutation({ mutationFn: () => lifecycleApi.assignTitle(membershipId, Number(titleId), !(assigned.data ?? []).length),
    onSuccess: (data) => { setTitleId(""); client.setQueryData(key, data); } });
  const remove = useMutation({ mutationFn: (id: number) => lifecycleApi.unassignTitle(membershipId, id), onSuccess: (data) => client.setQueryData(key, data) });
  const free = (titles.data ?? []).filter((title) => !title.archived_at && !(assigned.data ?? []).some((row) => row.title.id === title.id));
  return <div className="grid gap-2">
    <div className="flex flex-wrap gap-2">{(assigned.data ?? []).map((row) => <span key={row.id} className="flex items-center gap-1">
      <StatusPill tone={row.is_primary ? "accent" : "neutral"} label={row.is_primary ? t`${ph({ titleName: row.title.name })} (on card)` : row.title.name} />
      <button className="desk-button" type="button" aria-label={t`Remove ${ph({ titleName: row.title.name })}`} disabled={remove.isPending} onClick={() => remove.mutate(row.title.id)}>{t`Remove`}</button>
    </span>)}</div>
    {assigned.isError ? <ErrorBlock error={assigned.error} resource={t`titles`} onRetry={() => { void assigned.refetch(); }} /> : null}
    {assigned.isSuccess && free.length ? <div className="flex flex-wrap items-end gap-2">
      <Field label={t`Add title`}><select className="desk-input max-w-full" value={titleId} onChange={(event) => setTitleId(event.target.value)}>
        <option value="">{t`Choose…`}</option>{free.map((title) => <option key={title.id} value={title.id}>{title.name}</option>)}</select></Field>
      <button className="desk-button" type="button" disabled={!titleId || assign.isPending} onClick={() => assign.mutate()}>{t`Add`}</button>
    </div> : null}
    {assign.error ?? remove.error ? <p role="alert" className="text-sm text-danger">{errorText(assign.error ?? remove.error)}</p> : null}
  </div>;
}

function ConsentList({ membershipId }: { membershipId: number }) {
  const consents = useQuery({ queryKey: lifecycleKeys.member(membershipId, "consents"), queryFn: () => lifecycleApi.consents(membershipId) });
  if (consents.isPending) return <p className="text-sm text-muted">{t`Loading consents…`}</p>;
  if (consents.isError) return <ErrorBlock error={consents.error} resource={t`consents`} onRetry={() => { void consents.refetch(); }} />;
  if (!consents.data.length) return <p className="text-sm text-muted">{t`No consents recorded.`}</p>;
  return <ul className="grid gap-1 text-sm">{consents.data.map((row) => <li key={row.id}>
    {t`${ph({ purpose: row.purpose })}: given ${ph({ givenAt: formatDate(row.given_at) })}`}{row.withdrawn_at ? t`, withdrawn ${ph({ withdrawnAt: formatDate(row.withdrawn_at) })}` : ""}
    {row.notice_version ? t` (notice ${ph({ noticeVersion: row.notice_version })})` : ""}</li>)}</ul>;
}

/** X13, X16, X10, X28 (and the O-B1 unit) for one member, each section only while its switch is on. */
export function MemberLifecycleDetails({ membershipId, makerspaceId, features }: { membershipId: number; makerspaceId: number; features: string[] }) {
  const history = useQuery({ queryKey: lifecycleKeys.member(membershipId, "history"), queryFn: () => lifecycleApi.history(membershipId),
    enabled: on(features, "history") });
  return <div className="mt-6 grid gap-6">
    {on(features, "records") ? <section aria-label={t`Record`}><h3 className="title-section mb-2">{t`Record`}</h3><RecordForm membershipId={membershipId} /></section> : null}
    {on(features, "units") ? <section aria-label={t`Unit`}><h3 className="title-section mb-2">{t`Unit`}</h3><MemberUnitField membershipId={membershipId} makerspaceId={makerspaceId} /></section> : null}
    {on(features, "groupings") ? <section aria-label={t`Groupings`}><h3 className="title-section mb-2">{t`Groupings`}</h3><MemberGroupingsField membershipId={membershipId} makerspaceId={makerspaceId} /></section> : null}
    {on(features, "titles") ? <section aria-label={t`Titles`}><h3 className="title-section mb-2">{t`Titles`}</h3><TitleChips membershipId={membershipId} makerspaceId={makerspaceId} /></section> : null}
    {on(features, "consent") ? <section aria-label={t`Consents`}><h3 className="title-section mb-2">{t`Consents`}</h3><ConsentList membershipId={membershipId} /></section> : null}
    {on(features, "history") ? <section aria-label={t`History`}><h3 className="title-section mb-2">{t`History`}</h3>{history.isError ? <ErrorBlock error={history.error} resource={t`history`} onRetry={() => { void history.refetch(); }} /> : history.isPending ? <p className="text-sm text-muted">{t`Loading history…`}</p> : <MembershipTimeline entries={history.data} />}</section> : null}
  </div>;
}
