import { ph, t } from "@lingui/core/macro";
import { useId, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { LogoLoader } from "../../../components/LogoLoader";
import { ConfirmDialog, EmptyState, ErrorText } from "../../../components/ui";
import { isSurfaceOff } from "../../../lib/api";
import { isRetryable } from "../../../lib/api/errors";

import { SmartGroupsPanel } from "./SmartGroupsPanel";
import { groupingErrorText, groupingKeys, groupingsApi, useGroupingDimensions, type GroupingDimension } from "./groupingsApi";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { useUnsavedWork } from "../../../lib/unsavedWork";

type ArchivedRow = { id: number; name: string; kind: "dimension" | "value" | "group"; parentArchived?: boolean };

function ArchivedGroupings({ makerspaceId }: { makerspaceId: number }) {
  const panelId = useId();
  const [open, setOpen] = useState(false);
  const client = useQueryClient();
  const dimensions = useQuery({ queryKey: [...groupingKeys.dimensions(makerspaceId), "archived"],
    queryFn: () => groupingsApi.dimensions(makerspaceId, true), enabled: open, retry: false });
  const groups = useQuery({ queryKey: [...groupingKeys.smart(makerspaceId), "archived"],
    queryFn: () => groupingsApi.smartGroups(makerspaceId, true), enabled: open, retry: false });
  const archived: ArchivedRow[] = [];
  for (const dimension of dimensions.data?.dimensions ?? []) {
    if (dimension.archived) archived.push({ id: dimension.id, name: dimension.name, kind: "dimension" });
    for (const value of dimension.values.filter(row => row.archived)) {
      const parentArchived = dimension.archived || dimension.values.some(parent =>
        parent.id !== value.id && parent.archived && value.path.startsWith(parent.path));
      archived.push({ id: value.id, name: t`${ph({ dimensionName: dimension.name })} · ${ph({ name: value.name })}`, kind: "value", parentArchived });
    }
  }
  for (const group of groups.data ?? []) {
    if (group.archived) archived.push({ id: group.id, name: group.name, kind: "group" });
  }
  const restore = useMutation({
    mutationFn: async (row: ArchivedRow) => {
      if (row.kind === "dimension") await groupingsApi.restoreDimension(makerspaceId, row.id);
      else if (row.kind === "value") await groupingsApi.restoreValue(makerspaceId, row.id);
      else await groupingsApi.restoreSmartGroup(makerspaceId, row.id);
    },
    onSuccess: () => client.invalidateQueries({ queryKey: groupingKeys.all(makerspaceId) }),
  });
  const error = restore.error ?? dimensions.error ?? groups.error;
  return <section className="grid gap-3">
    <button type="button" className="desk-button justify-self-start" aria-expanded={open} aria-controls={panelId}
      onClick={() => setOpen(value => !value)}>{t`Archived groupings`}</button>
    {open ? <div id={panelId} className="grid gap-3">
      {dimensions.isPending || groups.isPending ? <LiveStatus>{t`Loading archived groupings…`}</LiveStatus> : null}
      {error ? <ErrorText message={groupingErrorText(error)} /> : null}
      {!archived.length && dimensions.isSuccess && groups.isSuccess ? <p>{t`No archived groupings.`}</p> : null}
      <ul className="grid gap-2">{archived.map(row => <li key={`${row.kind}:${row.id}`}
        className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-line p-3">
        <span>{row.name}</span>
        {row.parentArchived ? <span className="text-sm text-muted">{t`Restore the parent first.`}</span>
          : <button type="button" className="desk-button" aria-label={t`Restore ${ph({ name: row.name })}`}
            disabled={restore.isPending} onClick={() => restore.mutate(row)}>{t`Restore`}</button>}
      </li>)}</ul>
    </div> : null}
  </section>;
}

/** One dimension: its values (add / archive) and whether the join form asks it. */
function DimensionCard({ makerspaceId, dimension, editable }: { makerspaceId: number; dimension: GroupingDimension; editable: boolean }) {
  const client = useQueryClient();
  const [name, setName] = useState("");
  useUnsavedWork(name !== "");
  const [parent, setParent] = useState("");
  // UX-B: archiving a dimension or value changes what members can pick and what scoped staff and smart groups match.
  const [confirm, setConfirm] = useState<{ kind: "dimension" } | { kind: "value"; id: number; name: string } | null>(null);
  const refresh = () => client.invalidateQueries({ queryKey: groupingKeys.all(makerspaceId) });
  const add = useMutation({ mutationFn: () => groupingsApi.createValue(makerspaceId, dimension.id, { name: name.trim(), parent_id: parent ? Number(parent) : null }),
    onSuccess: () => { setName(""); void refresh(); } });
  const archiveValue = useMutation({ mutationFn: (id: number) => groupingsApi.archiveValue(makerspaceId, id), onSuccess: () => { setConfirm(null); void refresh(); } });
  const archiveDimension = useMutation({ mutationFn: () => groupingsApi.archiveDimension(makerspaceId, dimension.id), onSuccess: () => { setConfirm(null); void refresh(); } });
  const patch = useMutation({ mutationFn: (input: { ask_on_join?: boolean; required_on_join?: boolean }) => groupingsApi.updateDimension(makerspaceId, dimension.id, input),
    onSuccess: () => void refresh() });
  const live = dimension.values.filter(value => !value.archived);
  const error = add.error ?? archiveValue.error ?? archiveDimension.error ?? patch.error;
  return <section aria-label={dimension.name} className="grid gap-3 rounded-lg border border-line p-4">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h3 className="title-section">{dimension.name} <span className="text-sm font-normal text-muted">{dimension.kind === "tree" ? t`(nested)` : t`(list)`}</span></h3>
      {editable ? <button type="button" className="desk-button" disabled={archiveDimension.isPending}
        onClick={() => setConfirm({ kind: "dimension" })}>{t`Archive`}</button> : null}
    </div>
    {editable ? <div className="flex flex-wrap gap-4">
      <label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" className="h-5 w-5 accent-accent" checked={dimension.ask_on_join}
        disabled={patch.isPending || dimension.required_on_join} onChange={event => patch.mutate({ ask_on_join: event.target.checked })} />{t`Ask on the join form`}</label>
      <label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" className="h-5 w-5 accent-accent" checked={dimension.required_on_join}
        disabled={patch.isPending} onChange={event => patch.mutate({ required_on_join: event.target.checked })} />{t`Required`}</label>
    </div> : null}
    {live.length ? <ul className="grid gap-1">{live.map(value => <li key={value.id} className="flex items-center justify-between gap-3 text-sm"
      style={{ paddingInlineStart: `${(value.path.split("/").length - 3) * 1.25}rem` }}>
      <span>{value.name}</span>
      {editable ? <button type="button" className="desk-button" disabled={archiveValue.isPending} aria-label={t`Archive ${ph({ name: value.name })}`}
        onClick={() => setConfirm({ kind: "value", id: value.id, name: value.name })}>{t`Archive`}</button> : null}</li>)}</ul>
      : <p className="text-sm text-muted">{t`No values yet.`}</p>}
    {editable ? <form className="flex flex-wrap items-end gap-3" onSubmit={event => { event.preventDefault(); if (name.trim()) add.mutate(); }}>
      <label className="grid gap-1 text-sm">{t`New value`}
        <input className="desk-input" value={name} maxLength={80} onChange={event => setName(event.target.value)} /></label>
      {dimension.kind === "tree" ? <label className="grid gap-1 text-sm">{t`Inside`}
        <select className="desk-input" value={parent} onChange={event => setParent(event.target.value)}>
          <option value="">{t`Top level`}</option>{live.map(value => <option key={value.id} value={value.id}>{value.name}</option>)}</select></label> : null}
      <button type="submit" className="desk-button-primary min-h-11" disabled={add.isPending || !name.trim()}>{t`Add value`}</button>
    </form> : null}
    {error && !confirm ? <ErrorText message={groupingErrorText(error)} /> : null}
    <ConfirmDialog open={confirm !== null} tone="danger" confirmLabel={t`Archive`}
      title={confirm?.kind === "value" ? t`Archive ${ph({ confirmName: confirm.name })}?` : t`Archive ${ph({ dimensionName: dimension.name })}?`}
      message={confirm?.kind === "value"
        ? t`Members and staff can no longer choose this value. Staff grouping limits and smart groups that use it stop matching it.`
        : t`The join form stops asking it and staff can no longer set it. Staff grouping limits and smart groups built on it stop matching.`}
      pending={archiveValue.isPending || archiveDimension.isPending} error={confirm?.kind === "value" ? archiveValue.error : archiveDimension.error}
      onCancel={() => { setConfirm(null); archiveValue.reset(); archiveDimension.reset(); }}
      onConfirm={() => { if (confirm?.kind === "value") archiveValue.mutate(confirm.id); else archiveDimension.mutate(); }} />
  </section>;
}

/**
 * Settings > People > Member groupings (decision 960): the dimensions and their values, then the saved smart groups.
 * `canManage` mirrors `manage_member_units`; a scoped caller (`scoped_dimension_ids`) sees only their own values and
 * the server refuses structure writes. Hidden entirely while `membership.groupings` is off (the server typed 404).
 */
export function GroupingsSettings({ makerspaceId, canManage }: { makerspaceId: number; canManage: boolean }) {
  const client = useQueryClient();
  const list = useGroupingDimensions(makerspaceId);
  const [name, setName] = useState("");
  useUnsavedWork(name !== "");
  const [kind, setKind] = useState<"list" | "tree">("list");
  const create = useMutation({ mutationFn: () => groupingsApi.createDimension(makerspaceId, { name: name.trim(), kind, ask_on_join: false, required_on_join: false }),
    onSuccess: () => { setName(""); void client.invalidateQueries({ queryKey: groupingKeys.all(makerspaceId) }); } });
  if (isSurfaceOff(list.error)) return null;
  if (list.isPending) return <LogoLoader label={t`Loading groupings…`} size={48} className="min-h-16 py-3" />;
  if (list.isError) return <ErrorText message={groupingErrorText(list.error)} onRetry={isRetryable(list.error) ? () => void list.refetch() : undefined} />;
  const editable = canManage && list.data.scoped_dimension_ids.length === 0;
  return <div className="grid gap-4">
    {editable ? <form className="flex flex-wrap items-end gap-3" onSubmit={event => { event.preventDefault(); if (name.trim()) create.mutate(); }}>
      <label className="grid gap-1 text-sm">{t`New dimension`}
        <input className="desk-input" value={name} maxLength={80} onChange={event => setName(event.target.value)} /></label>
      <label className="grid gap-1 text-sm">{t`Shape`}
        <select className="desk-input" value={kind} onChange={event => setKind(event.target.value as "list" | "tree")}>
          <option value="list">{t`Simple list`}</option><option value="tree">{t`Nested tree`}</option></select></label>
      <button type="submit" className="desk-button-primary min-h-11" disabled={create.isPending || !name.trim()}>{t`Add dimension`}</button>
    </form> : null}
    {create.error ? <ErrorText message={groupingErrorText(create.error)} /> : null}
    {list.data.dimensions.length ? list.data.dimensions.map(dimension =>
      <DimensionCard key={dimension.id} makerspaceId={makerspaceId} dimension={dimension} editable={editable} />)
      : <EmptyState title={t`No dimensions yet`} description={t`Add a dimension such as Region or Skill level, then its values.`} />}
    <SmartGroupsPanel makerspaceId={makerspaceId} dimensions={list.data.dimensions} />
    {editable ? <ArchivedGroupings makerspaceId={makerspaceId} /> : null}
  </div>;
}
