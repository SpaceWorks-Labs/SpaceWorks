import { ph, plural, t } from "@lingui/core/macro";
import { useId, useMemo, useState } from "react";
import { ConfirmDialog, ErrorBlock, Field } from "../../../components/ui";
import { StructuredApiError } from "../../../lib/api/errors";
import { actionErrorText } from "./ActionDialog";
import { limitLabel } from "./limitCopy";
import { fromInput, groupLimits, unifyLimits, validInput } from "./limitsModel";
import { typedNumberOrNaN } from "../../../lib/typedNumber";
import { useBulkSpaceLimits, useSpaceLimits } from "./limitsApi";
import { LogoLoader } from "../../../components/LogoLoader";
import { BoxArt } from "../../../components/BoxSpinner";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { useUnsavedForm } from "../../../lib/unsavedWork";

const LIMIT = 50;
type Space = { id: number; name: string };
type Change = { key: string; value: string; none: boolean };
const BLANK: Change = { key: "", value: "", none: false };

/**
 * Decision 284: set or clear the same limits on up to 50 spaces at once, all or nothing, after a recent
 * sign-in. The limit list comes from the first space's own payload, so new server keys appear here too.
 * Removing a limit is its own choice ("No limit"), never what an empty box means, and the change is confirmed first.
 */
export function BulkLimitsApply({ spaces }: { spaces: Space[] }) {
  const [open, setOpen] = useState(false);
  const [picked, setPicked] = useState<number[]>([]);
  const [changes, setChanges] = useState<Change[]>([BLANK]);
  const [confirming, setConfirming] = useState(false);
  const blockedId = useId();
  const offered = spaces.slice(0, LIMIT);
  const catalogue = useSpaceLimits(offered[0]?.id ?? 0, open);
  const rows = useMemo(() => catalogue.data ? unifyLimits(catalogue.data).filter(row => row.editable) : [], [catalogue.data]);
  const groups = useMemo(() => groupLimits(rows, catalogue.data?.areas), [rows, catalogue.data?.areas]);
  const apply = useBulkSpaceLimits();
  useUnsavedForm(changes);
  if (!offered.length) return null;
  const selected = picked.filter(id => offered.some(space => space.id === id));
  const chosen = changes.filter(change => change.key);
  const blocked = !selected.length ? t`Choose at least one space.`
    : !chosen.length ? t`Choose a limit to change.`
      : new Set(chosen.map(change => change.key)).size !== chosen.length ? t`The same limit is listed twice. Keep one of them.`
        : chosen.some(change => !change.none && !change.value.trim()) ? t`Type a value for each limit, or tick No limit.`
          : chosen.some(change => !change.none && !validInput(change.value)) ? t`Limits must be whole numbers of 0 or more.` : "";
  const removed = chosen.filter(change => change.none).length;
  const submit = () => {
    setConfirming(false);
    const set: Record<string, number> = {};
    const clear: string[] = [];
    for (const change of chosen) {
      const row = rows.find(item => item.key === change.key);
      if (change.none) clear.push(change.key);
      else set[change.key] = row ? fromInput(row, change.value) : typedNumberOrNaN(change.value);
    }
    apply.mutate({ makerspace_ids: selected, set, clear }, { onSuccess: () => { setPicked([]); setChanges([BLANK]); } });
  };
  const error = apply.error;
  const failed = error instanceof StructuredApiError && error.status === 409 && typeof error.body.failed_id === "number"
    ? t`No limits changed. ${ph({ offeredName: offered.find(space => space.id === error.body.failed_id)?.name ?? t`Space #${ph({ failedId: String(error.body.failed_id) })}` })} was refused: ${ph({ cause: typeof error.body.cause === "string" ? error.body.cause : error.message })}`
    : error ? actionErrorText(error) : "";
  const edit = (index: number, patch: Partial<Change>) => setChanges(current => current.map((item, at) => at === index ? { ...item, ...patch } : item));
  return <div className="grid gap-2">
    <button type="button" className="desk-button min-h-11 w-fit" aria-expanded={open} onClick={() => setOpen(value => !value)}>
      {open ? t`Close bulk limits` : t`Set limits on several spaces`}</button>
    {open ? <fieldset className="grid gap-4 rounded-xl border border-line bg-panel p-3" disabled={apply.isPending}>
      <legend className="title-section px-1">{t`Spaces on this page`}</legend>
      <label className="flex min-h-11 items-center gap-2 text-sm font-semibold">
        <input type="checkbox" className="h-4 w-4" checked={selected.length === offered.length}
          onChange={event => setPicked(event.target.checked ? offered.map(space => space.id) : [])} />{t`Select all ${ph({ offeredCount: offered.length })}`}
      </label>
      <ul className="grid gap-1 sm:grid-cols-2">{offered.map(space => <li key={space.id}><label className="flex min-h-11 items-center gap-2 text-sm">
        <input type="checkbox" className="h-4 w-4" checked={selected.includes(space.id)}
          onChange={() => setPicked(current => current.includes(space.id) ? current.filter(id => id !== space.id) : [...current, space.id])} />{space.name}
      </label></li>)}</ul>
      <div className="grid gap-2">
        <p className="text-sm font-semibold text-ink">{t`Limits to change`}</p>
        <p className="text-xs text-muted">{t`Tick No limit to remove a limit. Storage is in MB; money in whole currency units, per currency.`}</p>
        {catalogue.isLoading ? <LogoLoader label={t`Loading limits…`} size={48} className="min-h-16 py-3" /> : null}
        {catalogue.isError ? <ErrorBlock error={catalogue.error} resource={t`the list of limits`} onRetry={() => { void catalogue.refetch(); }} /> : null}
        {changes.map((change, index) => <div key={index} className="grid gap-2 sm:grid-cols-[minmax(0,1fr)_10rem_auto_auto] sm:items-end">
          <Field label={t`Limit ${ph({ number: index + 1 })}`}><select className="desk-input w-full" value={change.key} onChange={event => edit(index, { key: event.target.value })}>
            <option value="">{t`Choose a limit`}</option>
            {groups.map(group => <optgroup key={group.key} label={group.label}>
              {group.rows.map(row => <option key={row.key} value={row.key}>{limitLabel(row.key, row.label)}</option>)}</optgroup>)}
          </select></Field>
          <Field label={t`New value ${ph({ number: index + 1 })}`}><input className="desk-input w-full tabular-nums" inputMode="numeric" disabled={change.none}
            value={change.value} onChange={event => edit(index, { value: event.target.value })} /></Field>
          <label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" className="h-4 w-4" checked={change.none}
            aria-label={t`No limit ${ph({ number: index + 1 })}`} onChange={event => edit(index, { none: event.target.checked, value: "" })} />{t`No limit`}</label>
          <button type="button" className="desk-button-ghost min-h-11" disabled={changes.length === 1}
            onClick={() => setChanges(current => current.filter((_, at) => at !== index))}>{t`Remove`}</button>
        </div>)}
        <button type="button" className="desk-button-ghost min-h-11 w-fit" onClick={() => setChanges(current => [...current, BLANK])}>{t`Add another limit`}</button>
      </div>
      {blocked ? <p id={blockedId} className="text-sm text-muted">{blocked}</p> : null}
      <button type="button" className="desk-button-primary min-h-11 w-fit" aria-describedby={blocked ? blockedId : undefined}
        disabled={Boolean(blocked) || apply.isPending} onClick={() => setConfirming(true)}>
        {apply.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : plural(ph({ count: selected.length }), { one: "Apply to # space", other: "Apply to # spaces" })}</button>
      {apply.isSuccess ? <LiveStatus className="text-sm text-muted">{plural(ph({ updated: apply.data.updated }), { one: "Limits changed on # space.", other: "Limits changed on # spaces." })}</LiveStatus> : null}
      {failed ? <p role="alert" className="text-sm text-danger">{failed}</p> : null}
    </fieldset> : null}
    <ConfirmDialog open={confirming} tone={removed ? "danger" : "default"} title={t`Change limits on these spaces?`} confirmLabel={t`Change limits`}
      message={[plural(ph({ spaceCount: selected.length }), { one: "This changes # space at once.", other: "This changes # spaces at once." }),
        removed ? plural(removed, { one: "# limit is removed, so nothing caps it there any more.", other: "# limits are removed, so nothing caps them there any more." }) : ""].filter(Boolean).join(" ")}
      onCancel={() => setConfirming(false)} onConfirm={submit} />
  </div>;
}
