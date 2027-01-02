import { ph, plural, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ConfirmDialog, EmptyState, ErrorText } from "../../../components/ui";
import { groupingErrorText, groupingKeys, groupingsApi, useSmartGroups, useSmartQuestions, type GroupingDimension, type SmartCondition, type SmartGroup, type SmartQuestion } from "./groupingsApi";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { smartRuleLines } from "./smartRuleText";
import { isRetryable } from "../../../lib/api/errors";
import { useUnsavedWork } from "../../../lib/unsavedWork";

type Row = { negate: boolean; field: string; dimension: string; value: string; key: string };
const EMPTY_ROW: Row = { negate: false, field: "grouping", dimension: "", value: "", key: "" };

/** One builder row -> the server's leaf condition (null while the row is incomplete). */
export function rowToCondition(row: Row): SmartCondition | null {
  let leaf: SmartCondition | null = null;
  const number = Number(row.value);
  if (row.field === "grouping" && row.dimension && row.value) leaf = { field: "grouping", dimension: Number(row.dimension), op: "in", value: [number] };
  else if (row.field === "status" && row.value) leaf = { field: "status", op: "in", value: [row.value] };
  else if ((row.field === "joined" || row.field === "expires") && row.value !== "" && Number.isInteger(number) && number >= 0) {
    leaf = row.field === "joined" ? { field: "joined", op: "within_last_days", value: number } : { field: "expires", op: "within_next_days", value: number };
  } else if (row.field === "age_min" && row.value !== "" && Number.isInteger(number)) leaf = { field: "age", op: "gte", value: number };
  else if (row.field === "age_max" && row.value !== "" && Number.isInteger(number)) leaf = { field: "age", op: "lte", value: number };
  else if (row.field === "answer" && row.key.trim() && row.value.trim()) leaf = { field: "answer", key: row.key.trim(), op: "eq", value: row.value.trim() };
  return leaf && row.negate ? { not: leaf } : leaf;
}

type Questions = { rows: SmartQuestion[]; loading: boolean; error: unknown; retry: () => void };

function Builder({ makerspaceId, dimensions, questions: { rows: questions, loading, error, retry } }: { makerspaceId: number; dimensions: GroupingDimension[]; questions: Questions }) {
  const client = useQueryClient();
  const [name, setName] = useState("");
  const [mode, setMode] = useState<"all" | "any">("all");
  const [rows, setRows] = useState<Row[]>([EMPTY_ROW]);
  useUnsavedWork(name !== "" || JSON.stringify(rows) !== JSON.stringify([EMPTY_ROW]));
  const items = rows.map(rowToCondition);
  const complete = items.every(item => item !== null);
  const create = useMutation({
    mutationFn: () => groupingsApi.createSmartGroup(makerspaceId, { name: name.trim(), definition: { [mode]: items as SmartCondition[] } as SmartCondition }),
    onSuccess: () => { setName(""); setRows([EMPTY_ROW]); void client.invalidateQueries({ queryKey: groupingKeys.smart(makerspaceId) }); },
  });
  const set = (index: number, patch: Partial<Row>) => setRows(current => current.map((row, i) => i === index ? { ...row, ...patch } : row));
  return <form className="grid gap-3 rounded-lg border border-line p-4" aria-label={t`New smart group`}
    onSubmit={event => { event.preventDefault(); if (name.trim() && complete) create.mutate(); }}>
    <div className="flex flex-wrap items-end gap-3">
      <label className="grid gap-1 text-sm">{t`Smart group name`}
        <input className="desk-input" value={name} maxLength={80} onChange={event => setName(event.target.value)} /></label>
      <label className="grid gap-1 text-sm">{t`Members who match`}
        <select className="desk-input" value={mode} onChange={event => setMode(event.target.value as "all" | "any")}>
          <option value="all">{t`All of these`}</option><option value="any">{t`Any of these`}</option></select></label>
    </div>
    {rows.map((row, index) => {
      const dimension = dimensions.find(item => String(item.id) === row.dimension);
      const options = row.field === "answer" ? questions.find(question => question.id === row.key)?.options ?? [] : [];
      return <div key={index} className="flex flex-wrap items-end gap-3">
        <label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" className="h-5 w-5 accent-accent" checked={row.negate}
          onChange={event => set(index, { negate: event.target.checked })} />{t`Not`}</label>
        <label className="grid gap-1 text-sm">{t`Condition`}
          <select className="desk-input" value={row.field} onChange={event => set(index, { field: event.target.value, value: "", dimension: "", key: "" })}>
            <option value="grouping">{t`Grouping value`}</option><option value="status">{t`Status`}</option>
            <option value="joined">{t`Joined in the last N days`}</option><option value="expires">{t`Expires within N days`}</option>
            <option value="age_min">{t`Age at least`}</option><option value="age_max">{t`Age at most`}</option>
            <option value="answer">{t`Application answer`}</option></select></label>
        {row.field === "grouping" ? <>
          <label className="grid gap-1 text-sm">{t`Dimension`}
            <select className="desk-input" value={row.dimension} onChange={event => set(index, { dimension: event.target.value, value: "" })}>
              <option value="">{t`Choose…`}</option>{dimensions.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
          <label className="grid gap-1 text-sm">{t`Value`}
            <select className="desk-input" value={row.value} onChange={event => set(index, { value: event.target.value })}>
              <option value="">{t`Choose…`}</option>{(dimension?.values ?? []).filter(value => !value.archived).map(value => <option key={value.id} value={value.id}>{value.name}</option>)}</select></label>
        </> : row.field === "status" ? <label className="grid gap-1 text-sm">{t`Status`}
          <select className="desk-input" value={row.value} onChange={event => set(index, { value: event.target.value })}>
            <option value="">{t`Choose…`}</option><option value="active">{t`Active`}</option><option value="revoked">{t`Revoked`}</option></select></label> : <>
          {row.field === "answer" ? <label className="grid gap-1 text-sm">{t`Question`}
            <select className="desk-input" value={row.key} disabled={!questions.length} onChange={event => set(index, { key: event.target.value, value: "" })}>
              <option value="">{questions.length ? t`Choose…` : loading ? t`Loading questions…` : error ? t`The questions could not be loaded` : t`The application form has no question to match`}</option>
              {questions.map(question => <option key={question.id} value={question.id}>{question.label}</option>)}</select></label> : null}
          <label className="grid gap-1 text-sm">{row.field === "answer" ? t`Answer` : t`Number`}
            {options.length ? <select className="desk-input" value={row.value} onChange={event => set(index, { value: event.target.value })}>
              <option value="">{t`Choose…`}</option>{options.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}</select>
              : <input className="desk-input" value={row.value} inputMode={row.field === "answer" ? undefined : "numeric"}
                onChange={event => set(index, { value: event.target.value })} />}</label></>}
        {rows.length > 1 ? <button type="button" className="desk-button" onClick={() => setRows(current => current.filter((_, i) => i !== index))}>{t`Remove`}</button> : null}
      </div>;
    })}
    {error && rows.some(row => row.field === "answer") ? <ErrorText message={groupingErrorText(error)} onRetry={isRetryable(error) ? retry : undefined} /> : null}
    <div className="flex flex-wrap gap-3">
      <button type="button" className="desk-button" disabled={rows.length >= 10} onClick={() => setRows(current => [...current, EMPTY_ROW])}>{t`Add condition`}</button>
      <button type="submit" className="desk-button-primary min-h-11" disabled={create.isPending || !name.trim() || !complete}>{t`Save smart group`}</button>
    </div>
    {create.error ? <ErrorText message={groupingErrorText(create.error)} /> : null}
  </form>;
}

function Preview({ makerspaceId, groupId }: { makerspaceId: number; groupId: number }) {
  const [shown, setShown] = useState(false);
  const count = useQuery({ queryKey: [...groupingKeys.smart(makerspaceId), "preview", groupId], queryFn: () => groupingsApi.preview(makerspaceId, groupId), enabled: shown });
  return shown ? <LiveStatus as="span" className="text-sm text-muted">{count.data ? plural(ph({ count: count.data.count }), { one: "# matching member", other: "# matching members" }) : count.isError ? t`Couldn't count the matching members.` : t`Counting…`}</LiveStatus>
    : <button type="button" className="desk-button" onClick={() => setShown(true)}>{t`Preview`}</button>;
}

/** Saved smart groups (decision 960): AND/OR/NOT conditions used as a filter in the member list. */
export function SmartGroupsPanel({ makerspaceId, dimensions }: { makerspaceId: number; dimensions: GroupingDimension[] }) {
  const client = useQueryClient();
  const groups = useSmartGroups(makerspaceId);
  const questions = useSmartQuestions(makerspaceId);
  const names = { dimensions, question: (key: string) => questions.data?.find(question => question.id === key)?.label };
  const [confirm, setConfirm] = useState<SmartGroup | null>(null);
  const archive = useMutation({ mutationFn: (id: number) => groupingsApi.archiveSmartGroup(makerspaceId, id),
    onSuccess: () => { setConfirm(null); void client.invalidateQueries({ queryKey: groupingKeys.smart(makerspaceId) }); } });
  return <section aria-label={t`Smart groups`} className="grid gap-3">
    <h3 className="title-section">{t`Smart groups`}</h3>
    {groups.isError ? <ErrorText message={groupingErrorText(groups.error)} /> : null}
    {groups.data?.length ? <ul className="grid gap-2">{groups.data.map(group => <li key={group.id} className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-line p-3 text-sm">
      <div className="grid min-w-0 gap-1"><span className="font-semibold text-ink">{group.name}</span>
        <ul className="grid gap-1 text-muted" aria-label={t`Rules of ${ph({ groupName: group.name })}`}>{smartRuleLines(group.definition, names).map((line, index) =>
          <li key={index} className="[overflow-wrap:anywhere]" style={{ paddingInlineStart: `${line.depth}rem` }}>{line.text}</li>)}</ul></div>
      <span className="flex flex-wrap items-center gap-3"><Preview makerspaceId={makerspaceId} groupId={group.id} />
        <button type="button" className="desk-button" disabled={archive.isPending} aria-label={t`Archive ${ph({ groupName: group.name })}`} onClick={() => setConfirm(group)}>{t`Archive`}</button></span>
    </li>)}</ul> : groups.isSuccess ? <EmptyState title={t`No smart groups yet`} description={t`Save a set of conditions to reuse it as a member filter.`} /> : null}
    <ConfirmDialog open={Boolean(confirm)} tone="danger" pending={archive.isPending}
      title={t`Archive ${ph({ confirmName: confirm?.name ?? "" })}?`} confirmLabel={t`Archive`}
      message={t`This removes the smart group from the member register filters until you restore it.`}
      error={archive.error ? new Error(groupingErrorText(archive.error)) : undefined}
      onCancel={() => { setConfirm(null); archive.reset(); }} onConfirm={() => { if (confirm) archive.mutate(confirm.id); }} />
    <Builder makerspaceId={makerspaceId} dimensions={dimensions}
      questions={{ rows: questions.data ?? [], loading: questions.isPending, error: questions.error, retry: () => void questions.refetch() }} />
  </section>;
}
