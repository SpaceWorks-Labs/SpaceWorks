import { t } from "@lingui/core/macro";
import { useId } from "react";
import type { Tab } from "../../components/ui";
import type { HubFilters, HubType } from "./requestsHubApi";
import { statusLabel, typePlural } from "./requestsHubLabels";

/** "All" plus each type with something waiting; the chosen type stays visible even at zero. */
export function hubTabs(types: HubType[], total: number, selected: string): Tab[] {
  if (!types.length) return [];
  return [{ key: "all", label: t`All`, count: total },
    ...types.filter(row => row.pending > 0 || row.key === selected).map(row => ({ key: row.key, label: typePlural(row.key), count: row.pending }))];
}

export function HubSort({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  const id = useId();
  return <span className="flex items-center gap-2">
    <label htmlFor={id} className="text-sm font-semibold">{t`Sort`}</label>
    <select id={id} className="desk-input min-h-11" value={value} onChange={event => onChange(event.target.value)}>
      <option value="">{t`Oldest first`}</option>
      <option value="-created_at">{t`Newest first`}</option>
      <option value="due_at">{t`Due soonest`}</option>
    </select>
  </span>;
}

type ControlsProps = { types: HubType[]; values: HubFilters; onChange: (key: string, value: string) => void };

/**
 * The filters inside the shared filter popover. A control is offered only when it can match something: status
 * once a single type is chosen (statuses are per type), assignment and overdue only when a listed type has them.
 */
export function HubFilterControls({ types, values, onChange }: ControlsProps) {
  const id = useId();
  const chosen = types.find(row => row.key === values.type);
  const canAssign = (chosen ? [chosen] : types).some(row => row.has_assignee);
  const canDue = (chosen ? [chosen] : types).some(row => row.has_due);
  return <div className="grid min-w-0 gap-3 sm:grid-cols-2">
    {chosen && chosen.statuses.length > 1 ? <label className="grid gap-1 text-sm font-semibold">{t`Status`}
      <select className="desk-input min-h-11" value={values.status} onChange={event => onChange("status", event.target.value)}>
        <option value="">{t`Any waiting status`}</option>
        {chosen.statuses.map(status => <option key={status} value={status}>{statusLabel(status)}</option>)}
      </select></label> : null}
    {canAssign ? <label className="grid gap-1 text-sm font-semibold">{t`Assigned`}
      <select className="desk-input min-h-11" value={values.assigned} onChange={event => onChange("assigned", event.target.value)}>
        <option value="">{t`Anyone or no one`}</option>
        <option value="me">{t`Assigned to me`}</option>
        <option value="unassigned">{t`Unassigned`}</option>
        <option value="assigned">{t`Assigned to someone`}</option>
      </select></label> : null}
    <label className="grid gap-1 text-sm font-semibold" htmlFor={`${id}-after`}>{t`Asked on or after`}
      <input id={`${id}-after`} type="date" className="desk-input min-h-11" value={values.created_after}
        max={values.created_before || undefined} onChange={event => onChange("created_after", event.target.value)} /></label>
    <label className="grid gap-1 text-sm font-semibold" htmlFor={`${id}-before`}>{t`Asked on or before`}
      <input id={`${id}-before`} type="date" className="desk-input min-h-11" value={values.created_before}
        min={values.created_after || undefined} onChange={event => onChange("created_before", event.target.value)} /></label>
    {canDue ? <label className="flex min-h-11 items-center gap-2 text-sm font-semibold sm:col-span-2">
      <input type="checkbox" className="size-5" checked={values.overdue === "true"}
        onChange={event => onChange("overdue", event.target.checked ? "true" : "")} />
      {t`Only overdue (past the due date or start time)`}</label> : null}
  </div>;
}
